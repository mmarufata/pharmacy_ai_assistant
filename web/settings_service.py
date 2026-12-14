
from sqlalchemy import text
from web.report_archive import get_engine
from web.audit_service import record_action


class SettingsError(Exception):
    pass


def read_settings():
    with get_engine().connect() as conn:
        row = conn.execute(text("""
            SELECT *
            FROM public.settings
            WHERE id = 1
        """)).mappings().one()

    return {
        "pharmacyName": row["pharmacy_name"],
        "pharmacyPhone": row["pharmacy_phone"],
        "pharmacyEmail": row["pharmacy_email"],
        "criticalStockLimit": row["critical_stock_limit"],
        "expiryWarningDays": row["expiry_warning_days"],
        "weeklyReport": row["weekly_report"],
        "monthlyReport": row["monthly_report"]
    }


def update_settings(data, user_id):

    if not isinstance(data, dict):
        raise SettingsError("Invalid settings payload.")

    fields = {
        "pharmacyName": "pharmacy_name",
        "pharmacyPhone": "pharmacy_phone",
        "pharmacyEmail": "pharmacy_email",
        "criticalStockLimit": "critical_stock_limit",
        "expiryWarningDays": "expiry_warning_days",
        "weeklyReport": "weekly_report",
        "monthlyReport": "monthly_report"
    }

    values = {}

    for key, column in fields.items():

        if key not in data:
            continue

        value = data[key]

        if key in (
            "pharmacyName",
            "pharmacyPhone",
            "pharmacyEmail"
        ):
            if not isinstance(value, str):
                raise SettingsError("Invalid text value.")

            value = value.strip()

            limit = {
                "pharmacyName": 200,
                "pharmacyPhone": 30,
                "pharmacyEmail": 254
            }[key]

            if len(value) > limit:
                raise SettingsError("Text value too long.")

        elif key == "criticalStockLimit":

            if type(value) is not int or not 0 <= value <= 2147483647:
                raise SettingsError("Invalid stock limit.")

        elif key == "expiryWarningDays":

            if type(value) is not int or value not in (7, 15, 30, 60):
                raise SettingsError("Invalid expiry warning days.")

        elif key in ("weeklyReport", "monthlyReport"):

            if type(value) is not bool:
                raise SettingsError("Invalid report setting.")

        values[column] = value

    if not values:
        raise SettingsError("No valid settings supplied.")

    with get_engine().begin() as conn:

        database = conn.execute(
            text("SELECT current_database()")
        ).scalar_one()

        if database != "pharmacy_test":
            raise SettingsError("Unsafe database.")

        conn.execute(text("SET LOCAL lock_timeout = '5s'"))

        admin = conn.execute(text("""
            SELECT user_id
            FROM public.users
            WHERE user_id = :user_id
              AND role = 'admin'
              AND is_active = TRUE
        """), {"user_id": user_id}).scalar_one_or_none()

        if admin is None:
            raise PermissionError("Administrator required.")

        current = conn.execute(text("""
            SELECT *
            FROM public.settings
            WHERE id = 1
            FOR UPDATE
        """)).mappings().one()

        changed = {
            key: value
            for key, value in values.items()
            if current[key] != value
        }

        if changed:

            assignments = ", ".join(
                column + " = :" + column
                for column in changed
            )

            conn.execute(
                text(
                    "UPDATE public.settings SET "
                    + assignments
                    + ", updated_at = CURRENT_TIMESTAMP "
                    + "WHERE id = 1"
                ),
                changed
            )

            record_action(
                conn,
                user_id,
                "settings_updated",
                "Settings: " + ", ".join(sorted(changed))
            )

    return read_settings()
