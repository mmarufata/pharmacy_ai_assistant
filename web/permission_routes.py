from flask import request, jsonify, g, current_app

from web.permission_service import (
    get_permission_profile,
    save_permission_profile,
    PermissionConfigError
)


def register_permission_routes(app):

    def execute(operation):

        try:

            response = jsonify(operation())
            response.headers["Cache-Control"] = "no-store"
            return response

        except PermissionError:

            return jsonify({
                "success": False,
                "message": "Yonetici yetkisi gerekli."
            }), 403

        except PermissionConfigError as exc:

            return jsonify({
                "success": False,
                "message": str(exc)
            }), exc.status

        except Exception:

            current_app.logger.exception("Permission configuration failed")

            return jsonify({
                "success": False,
                "message": "Yetki islemi tamamlanamadi."
            }), 500

    @app.get("/api/staff/<int:user_id>/permissions")
    def get_user_permissions_api(user_id):

        return execute(lambda: get_permission_profile(
            user_id, g.current_user["user_id"]
        ))

    @app.put("/api/staff/<int:user_id>/permissions")
    def save_user_permissions_api(user_id):

        return execute(lambda: save_permission_profile(
            user_id,
            request.get_json(silent=True),
            g.current_user["user_id"]
        ))
