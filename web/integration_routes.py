
from flask import jsonify, request, g, send_file, current_app
from web.postgres_db import get_engine
from web.integration_service import (
    IntegrationError, MAX_BYTES,
    preview_import, apply_import, detail, history, export_data
)


def register_integration_routes(app):

    def execute(operation):

        try:

            result = operation()

            if isinstance(result, dict):
                result = jsonify(result)

            result.headers["Cache-Control"] = "no-store"

            return result

        except IntegrationError as exc:

            return jsonify({
                "success": False,
                "message": str(exc)
            }), exc.status

        except Exception:

            current_app.logger.exception("Automation integration failed")

            return jsonify({
                "success": False,
                "message": "Entegrasyon islemi tamamlanamadi."
            }), 500

    @app.post("/api/integrations/preview")
    def preview_integration_api():

        def operation():

            if request.content_length and request.content_length > MAX_BYTES + 65536:
                raise IntegrationError("Dosya boyutu cok buyuk.", 413)

            upload = request.files.get("file")

            if not upload:
                raise IntegrationError("Dosya seciniz.")

            content = upload.read(MAX_BYTES + 1)

            with get_engine().begin() as conn:

                return preview_import(
                    conn,
                    upload.filename or "",
                    request.form.get("source", ""),
                    content,
                    g.current_user["user_id"]
                )

        return execute(operation)

    @app.post("/api/integrations/<int:run_id>/apply")
    def apply_integration_api(run_id):

        def operation():

            with get_engine().begin() as conn:
                return apply_import(
                    conn, run_id, g.current_user["user_id"]
                )

        return execute(operation)

    @app.get("/api/integrations/history")
    def get_integrations_api():

        def operation():

            with get_engine().connect() as conn:
                return history(conn, g.current_user["user_id"])

        return execute(operation)

    @app.get("/api/integrations/<int:run_id>")
    def get_integration_detail_api(run_id):

        def operation():

            with get_engine().connect() as conn:
                return detail(conn, run_id, g.current_user["user_id"])

        return execute(operation)

    @app.get("/api/integrations/export")
    def export_integration_api():

        def operation():

            with get_engine().connect() as conn:

                output, filename, mimetype = export_data(
                    conn,
                    g.current_user["user_id"],
                    request.args.get("format", "xlsx")
                )

            return send_file(
                output, download_name=filename,
                mimetype=mimetype, as_attachment=True
            )

        return execute(operation)
