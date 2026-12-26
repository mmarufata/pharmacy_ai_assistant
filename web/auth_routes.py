import secrets
from datetime import timedelta
from pathlib import Path
from hmac import compare_digest

from flask import (
    Blueprint, request, jsonify, session
)

from web.auth_service import (
    authenticate_user,
    get_authenticated_user
)


auth = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth.route("/csrf", methods=["GET"])
def csrf_token():

    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    return jsonify({
        "success": True,
        "csrf_token": session["csrf_token"]
    })


def valid_csrf():

    expected = session.get("csrf_token")
    supplied = request.headers.get("X-CSRF-Token", "")

    return (
        isinstance(expected, str)
        and bool(expected)
        and expected.isascii()
        and supplied.isascii()
        and compare_digest(expected, supplied)
    )


@auth.route("/login", methods=["POST"])
def login():
    from web.audit_service import record_session_action

    if not valid_csrf():
        return jsonify({
            "success": False,
            "message": "Invalid security token."
        }), 403

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid request."
        }), 400

    user = authenticate_user(
        data.get("email"),
        data.get("password")
    )

    if user is None:
        return jsonify({
            "success": False,
            "message": "Invalid credentials or inactive account."
        }), 401

    session.clear()
    session.permanent = True
    session["user_id"] = user["user_id"]
    session["login_context"] = secrets.token_urlsafe(32)

    record_session_action(
        user["user_id"], "login"
    )
    session["csrf_token"] = secrets.token_urlsafe(32)

    return jsonify({
        "success": True,
        "user": user,
        "csrf_token": session["csrf_token"]
    })


@auth.route("/logout", methods=["POST"])
def logout():
    from web.audit_service import record_session_action

    if not valid_csrf():
        return jsonify({
            "success": False,
            "message": "Invalid security token."
        }), 403

    user_id = session.get("user_id")

    session.clear()

    record_session_action(user_id, "logout")

    return jsonify({"success": True})


@auth.after_request
def prevent_auth_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@auth.route("/me", methods=["GET"])
def current_user():

    user = get_authenticated_user(
        session.get("user_id")
    )

    if user is None:
        session.pop("user_id", None)

        return jsonify({
            "success": False,
            "message": "Authentication required."
        }), 401

    from web.permission_service import effective_permissions

    user = dict(user)
    user["permissions"] = effective_permissions(user)

    return jsonify({
        "success": True,
        "user": user,
        "login_context": session.get("login_context")
    })


def register_auth_routes(app):

    key_path = Path(__file__).resolve().parent / ".session_secret"

    app.config.update(
        SECRET_KEY=key_path.read_text(
            encoding="utf-8"
        ).strip(),
        SESSION_COOKIE_NAME="eczane_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=False,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_REFRESH_EACH_REQUEST=False
    )

    app.register_blueprint(auth)
