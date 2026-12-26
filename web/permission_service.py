from sqlalchemy import text
from web.postgres_db import get_engine
from web.audit_service import record_action


ALL = {"admin", "pharmacist", "staff"}
CLINICAL = {"admin", "pharmacist"}


PERMISSION_ROLES = {
    "sales_financials": ALL,
    "create_sales": ALL,
    "refund_sales": CLINICAL,
    "edit_products": CLINICAL,
    "manage_customers": ALL,
    "manage_prescriptions": ALL,
    "use_ai": CLINICAL
}


ENDPOINT_RULES = {
    "get_sales": ("sales_financials",),
    "get_daily_report": ("sales_financials",),
    "get_range_report": ("sales_financials",),

    "create_sale": ("create_sales",),
    "refund_sale": ("refund_sales",),

    "add_product": ("edit_products",),
    "update_product": ("edit_products",),
    "delete_product": ("edit_products",),

    "add_customer": ("manage_customers",),
    "update_customer": ("manage_customers",),
    "delete_customer": ("manage_customers",),

    "add_prescription": ("manage_prescriptions",),
    "complete_prescription": ("manage_prescriptions",),
    "cancel_prescription": ("manage_prescriptions",),

    "query": ("use_ai", "sales_financials"),
    "get_query_history": ("use_ai", "sales_financials"),
    "stock_analysis": ("use_ai", "sales_financials")
}


class PermissionConfigError(Exception):

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def schema_available(conn):

    return conn.execute(text("""
        SELECT to_regclass('public.user_permissions') IS NOT NULL
    """)).scalar_one()


def profile_values(conn, user):

    role = user["role"]

    values = {
        key: role in roles
        for key, roles in PERMISSION_ROLES.items()
    }

    if role == "admin":
        return values

    if not schema_available(conn):
        return dict.fromkeys(PERMISSION_ROLES, False)

    if role == "staff":
        values["sales_financials"] = False

    overrides = conn.execute(text("""
        SELECT permission_key, allowed
        FROM public.user_permissions
        WHERE user_id = :id
    """), {"id": user["user_id"]}).mappings().all()

    for row in overrides:

        key = row["permission_key"]

        if key in PERMISSION_ROLES:

            values[key] = (
                role in PERMISSION_ROLES[key]
                and row["allowed"]
            )

    return values


def apply_dependencies(values):

    effective = dict(values)

    if not effective["sales_financials"]:
        effective["use_ai"] = False

    return effective


def effective_permissions(user):

    if user["role"] == "admin":
        return dict.fromkeys(PERMISSION_ROLES, True)

    with get_engine().connect() as conn:
        return apply_dependencies(profile_values(conn, user))


def endpoint_allowed(user, endpoint):

    required = ENDPOINT_RULES.get(endpoint, ())

    if not required or user["role"] == "admin":
        return True

    permissions = effective_permissions(user)

    return all(permissions.get(key, False) for key in required)


def require_admin(conn, actor_id):

    allowed = conn.execute(text("""
        SELECT EXISTS (
            SELECT 1
            FROM public.users
            WHERE user_id = :id
              AND role = 'admin'
              AND is_active = TRUE
        )
    """), {"id": actor_id}).scalar_one()

    if not allowed:
        raise PermissionError("Administrator required.")


def target_user(conn, user_id, lock=False):

    query = """
        SELECT user_id, role, is_active
        FROM public.users
        WHERE user_id = :id
    """

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(text(query), {
        "id": user_id
    }).mappings().one_or_none()

    if row is None:
        raise PermissionConfigError("Personel bulunamadi.", 404)

    if row["role"] == "admin":
        raise PermissionConfigError(
            "Yonetici izinleri degistirilemez.", 403
        )

    return row


def build_profile(conn, user):

    values = profile_values(conn, user)

    return {
        "success": True,
        "user_id": user["user_id"],
        "role": user["role"],
        "permissions": values,
        "effective": apply_dependencies(values),
        "configurable": [
            key for key, roles in PERMISSION_ROLES.items()
            if user["role"] in roles
        ]
    }


def get_permission_profile(user_id, actor_id):

    with get_engine().connect() as conn:

        require_admin(conn, actor_id)

        if not schema_available(conn):
            raise PermissionConfigError(
                "Yetki migration eksik.", 503
            )

        user = target_user(conn, user_id)

        return build_profile(conn, user)


def save_permission_profile(user_id, data, actor_id):

    if not isinstance(data, dict):
        raise PermissionConfigError("Gecersiz istek.")

    values = data.get("permissions")

    if not isinstance(values, dict) or not values:
        raise PermissionConfigError("Gecersiz yetki listesi.")

    with get_engine().begin() as conn:

        database = conn.execute(
            text("SELECT current_database()")
        ).scalar_one()

        if database != "pharmacy_test":
            raise PermissionConfigError(
                "Kisisel yetkiler test asamasinda.", 503
            )

        require_admin(conn, actor_id)

        user = target_user(conn, user_id, lock=True)

        for key, allowed in values.items():

            if key not in PERMISSION_ROLES or type(allowed) is not bool:
                raise PermissionConfigError("Gecersiz yetki.")

            if user["role"] not in PERMISSION_ROLES[key]:
                raise PermissionConfigError(
                    "Rolun izin vermedigi yetki degistirilemez.",
                    403
                )

        for key, allowed in values.items():

            conn.execute(text("""
                INSERT INTO public.user_permissions (
                    user_id, permission_key, allowed, updated_by
                )
                VALUES (
                    :user_id, :key, :allowed, :actor_id
                )
                ON CONFLICT (user_id, permission_key)
                DO UPDATE SET
                    allowed = EXCLUDED.allowed,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = CURRENT_TIMESTAMP
            """), {
                "user_id": user_id,
                "key": key,
                "allowed": allowed,
                "actor_id": actor_id
            })

        record_action(
            conn, actor_id, "permissions_updated",
            "User #" + str(user_id) + " permissions updated"
        )

        return build_profile(conn, user)
