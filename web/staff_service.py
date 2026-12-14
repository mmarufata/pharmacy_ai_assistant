
import re

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from web.postgres_db import get_engine


VALID_ROLES = {"admin", "pharmacist", "staff"}


class StaffError(Exception):

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def protect_database(conn):

    database = conn.execute(text(
        "SELECT current_database()"
    )).scalar_one()

    if database != "pharmacy_test":
        raise StaffError(
            "Personel islemleri sadece test DB icin acik.",
            403
        )

    conn.execute(text(
        "SET LOCAL lock_timeout = '5s'"
    ))

    conn.execute(text("""
        LOCK TABLE public.users
        IN SHARE ROW EXCLUSIVE MODE
    """))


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
        raise StaffError("Yonetici yetkisi gerekli.", 403)


def validate_payload(data, require_password=False):

    if not isinstance(data, dict):
        raise StaffError("Gecersiz istek.")

    result = {}

    for field, limit in [
        ("first_name", 80),
        ("last_name", 80),
        ("email", 255)
    ]:
        value = data.get(field)

        if not isinstance(value, str):
            raise StaffError("Zorunlu alan eksik: " + field)

        value = value.strip()

        if not value or len(value) > limit:
            raise StaffError("Gecersiz alan: " + field)

        result[field] = value

    result["email"] = result["email"].lower()

    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        result["email"]
    ):
        raise StaffError("Gecersiz e-posta adresi.")

    role = data.get("role")

    if not isinstance(role, str) or role not in VALID_ROLES:
        raise StaffError("Gecersiz kullanici rolu.")

    result["role"] = role

    password = data.get("password")

    if require_password or password not in (None, ""):

        if (
            not isinstance(password, str)
            or not 10 <= len(password) <= 128
            or not password.strip()
        ):
            raise StaffError(
                "Sifre 10-128 karakter olmalidir."
            )

        result["password_hash"] = generate_password_hash(
            password
        )

    return result


def log_action(conn, actor_id, target_id, action):

    conn.execute(text("""
        INSERT INTO public.audit_logs (
            user_id,
            action_type,
            action_description
        )
        VALUES (
            :actor_id,
            :action,
            :description
        )
    """), {
        "actor_id": actor_id,
        "action": action,
        "description": "User #" + str(target_id)
    })


def list_staff(actor_id):

    with get_engine().connect() as conn:

        require_admin(conn, actor_id)

        rows = conn.execute(text("""
            SELECT
                u.user_id,
                u.first_name,
                u.last_name,
                u.email,
                u.role,
                u.is_active,
                u.created_at,
                u.deactivated_at,
                COALESCE(r.total, 0)
                    AS prescription_count,
                COALESCE(s.total, 0)
                    AS sale_count
            FROM public.users u
            LEFT JOIN (
                SELECT user_id, COUNT(*) AS total
                FROM public.prescriptions
                GROUP BY user_id
            ) r ON r.user_id = u.user_id
            LEFT JOIN (
                SELECT user_id, COUNT(*) AS total
                FROM public.sales
                GROUP BY user_id
            ) s ON s.user_id = u.user_id
            ORDER BY u.is_active DESC, u.user_id
        """)).mappings().all()

        return [dict(row) for row in rows]


def create_staff(data, actor_id):

    payload = validate_payload(
        data,
        require_password=True
    )

    try:

        with get_engine().begin() as conn:

            protect_database(conn)
            require_admin(conn, actor_id)

            exists = conn.execute(text("""
                SELECT EXISTS (
                    SELECT 1 FROM public.users
                    WHERE LOWER(email) = :email
                )
            """), payload).scalar_one()

            if exists:
                raise StaffError(
                    "Bu e-posta zaten kayitli.", 409
                )

            user_id = conn.execute(text("""
                INSERT INTO public.users (
                    first_name,
                    last_name,
                    email,
                    password_hash,
                    role,
                    is_active
                )
                VALUES (
                    :first_name,
                    :last_name,
                    :email,
                    :password_hash,
                    :role,
                    TRUE
                )
                RETURNING user_id
            """), payload).scalar_one()

            log_action(
                conn, actor_id, user_id, "staff_created"
            )

            return {
                "success": True,
                "user_id": user_id
            }

    except IntegrityError:
        raise StaffError(
            "Personel kaydi olusturulamadi.", 409
        )


def update_staff(user_id, data, actor_id):

    payload = validate_payload(data)

    try:

        with get_engine().begin() as conn:

            protect_database(conn)
            require_admin(conn, actor_id)

            current = conn.execute(text("""
                SELECT user_id, role, is_active
                FROM public.users
                WHERE user_id = :id
                FOR UPDATE
            """), {"id": user_id}).mappings().first()

            if not current:
                raise StaffError(
                    "Personel bulunamadi.", 404
                )

            if (
                user_id == actor_id
                and payload["role"] != "admin"
            ):
                raise StaffError(
                    "Kendi yonetici yetkinizi kaldiramazsiniz.",
                    409
                )

            exists = conn.execute(text("""
                SELECT EXISTS (
                    SELECT 1 FROM public.users
                    WHERE LOWER(email) = :email
                      AND user_id <> :id
                )
            """), {
                "email": payload["email"],
                "id": user_id
            }).scalar_one()

            if exists:
                raise StaffError(
                    "Bu e-posta zaten kayitli.", 409
                )

            payload["id"] = user_id

            password_sql = ""

            if "password_hash" in payload:
                password_sql = ", password_hash = :password_hash"

            conn.execute(text("""
                UPDATE public.users
                SET first_name = :first_name,
                    last_name = :last_name,
                    email = :email,
                    role = :role
            """ + password_sql + """
                WHERE user_id = :id
            """), payload)

            log_action(
                conn, actor_id, user_id, "staff_updated"
            )

            return {"success": True}

    except IntegrityError:
        raise StaffError(
            "Personel guncellenemedi.", 409
        )


def set_staff_status(user_id, is_active, actor_id):

    if type(is_active) is not bool:
        raise StaffError("Gecersiz hesap durumu.")

    with get_engine().begin() as conn:

        protect_database(conn)
        require_admin(conn, actor_id)

        if user_id == actor_id and not is_active:
            raise StaffError(
                "Kendi hesabinizi kapatamazsiniz.", 409
            )

        current = conn.execute(text("""
            SELECT user_id, role, is_active
            FROM public.users
            WHERE user_id = :id
            FOR UPDATE
        """), {"id": user_id}).mappings().first()

        if not current:
            raise StaffError(
                "Personel bulunamadi.", 404
            )

        if current["is_active"] == is_active:
            return {
                "success": True,
                "changed": False
            }

        if current["role"] == "admin" and not is_active:

            count = conn.execute(text("""
                SELECT COUNT(*)
                FROM public.users
                WHERE role = 'admin'
                  AND is_active = TRUE
            """)).scalar_one()

            if count <= 1:
                raise StaffError(
                    "Son yonetici hesabi kapatilamaz.",
                    409
                )

        conn.execute(text("""
            UPDATE public.users
            SET is_active = :active,
                deactivated_at = CASE
                    WHEN :active THEN NULL
                    ELSE CURRENT_TIMESTAMP
                END
            WHERE user_id = :id
        """), {
            "active": is_active,
            "id": user_id
        })

        log_action(
            conn,
            actor_id,
            user_id,
            "staff_activated"
            if is_active else "staff_deactivated"
        )

        return {
            "success": True,
            "changed": True
        }
