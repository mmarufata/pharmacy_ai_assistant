from sqlalchemy import text
from werkzeug.security import check_password_hash
from web.postgres_db import get_engine


VALID_ROLES = {"admin", "pharmacist", "staff"}


def authenticate_user(email, password):

    if not isinstance(email, str):
        return None

    if not isinstance(password, str):
        return None

    email = email.strip()

    if not email or not password:
        return None

    if len(email) > 255 or len(password) > 256:
        return None

    with get_engine().connect() as conn:

        user = conn.execute(
            text("""
                SELECT user_id,
                       first_name,
                       last_name,
                       email,
                       password_hash,
                       role
                FROM public.users
                WHERE email = :email AND is_active = TRUE
            """),
            {"email": email}
        ).mappings().one_or_none()

    if user is None:
        return None

    if user["role"] not in VALID_ROLES:
        return None

    try:
        valid = check_password_hash(
            user["password_hash"],
            password
        )
    except (ValueError, TypeError):
        return None

    if not valid:
        return None

    return {
        "user_id": user["user_id"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
        "email": user["email"],
        "role": user["role"]
    }


def get_authenticated_user(user_id):

    if type(user_id) is not int or user_id <= 0:
        return None

    with get_engine().connect() as conn:

        user = conn.execute(
            text("""
                SELECT user_id,
                       first_name,
                       last_name,
                       email,
                       role
                FROM public.users
                WHERE user_id = :user_id AND is_active = TRUE
            """),
            {"user_id": user_id}
        ).mappings().one_or_none()

    if user is None:
        return None

    if user["role"] not in VALID_ROLES:
        return None

    return dict(user)
