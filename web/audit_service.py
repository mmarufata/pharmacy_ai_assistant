
import logging

from sqlalchemy import text
from web.postgres_db import get_engine


def record_action(conn, user_id, action, description):

    conn.execute(text("""
        INSERT INTO public.audit_logs (
            user_id,
            action_type,
            action_description
        )
        VALUES (
            :user_id,
            :action,
            :description
        )
    """), {
        "user_id": user_id,
        "action": action,
        "description": description
    })


def record_session_action(user_id, action):

    if type(user_id) is not int or user_id <= 0:
        return False

    try:

        with get_engine().begin() as conn:

            database = conn.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if database != "pharmacy_test":
                return False

            record_action(
                conn,
                user_id,
                action,
                "User #" + str(user_id)
            )

        return True

    except Exception:

        logging.getLogger(__name__).warning(
            "Session audit could not be recorded."
        )

        return False
