
from io import BytesIO

from flask import (
    jsonify, request, g, send_file, current_app
)

from web.report_service import get_period, ReportError
from web.report_archive import (
    archive_report,
    list_reports,
    get_archived_report
)
from web.report_export import build_pdf, build_excel


def register_report_routes(app):

    def execute(operation):

        try:

            response = operation()
            response.headers["Cache-Control"] = "no-store"
            return response

        except PermissionError:

            return jsonify({
                "success": False,
                "message": "Yonetici yetkisi gereklidir."
            }), 403

        except ReportError as error:

            return jsonify({
                "success": False,
                "message": str(error)
            }), 400

        except Exception:

            current_app.logger.exception("Report API error")

            return jsonify({
                "success": False,
                "message": "Rapor islemi tamamlanamadi."
            }), 500


    @app.get("/api/reports/history")
    def get_report_history():

        def operation():

            records = list_reports(
                g.current_user["user_id"]
            )

            return jsonify({
                "success": True,
                "reports": records
            })

        return execute(operation)


    @app.post("/api/reports/generate")
    def generate_management_report():

        def operation():

            data = request.get_json(silent=True)

            if not isinstance(data, dict):
                raise ReportError("Invalid report request.")

            period = data.get("period", "daily")

            if not isinstance(period, str):
                raise ReportError("Invalid report period.")

            start, end = get_period(
                period,
                data.get("start_date"),
                data.get("end_date")
            )

            result = archive_report(
                user_id=g.current_user["user_id"],
                report_type=period,
                start=start,
                end=end,
                source="manual"
            )

            return jsonify(result)

        return execute(operation)


    @app.get("/api/reports/<int:report_id>")
    def get_management_report(report_id):

        def operation():

            record = get_archived_report(
                g.current_user["user_id"],
                report_id
            )

            return jsonify({
                "success": True,
                "report": record
            })

        return execute(operation)


    @app.get(
        "/api/reports/<int:report_id>/download/<file_format>"
    )
    def download_management_report(report_id, file_format):

        def operation():

            if file_format not in {"pdf", "xlsx"}:
                raise ReportError("Invalid file format.")

            record = get_archived_report(
                g.current_user["user_id"],
                report_id
            )

            data = record["report_data"]

            if file_format == "pdf":

                content = build_pdf(data)
                mime = "application/pdf"

            else:

                content = build_excel(data)

                mime = (
                    "application/vnd.openxmlformats-"
                    "officedocument.spreadsheetml.sheet"
                )

            filename = (
                "EczaneAI_Rapor_"
                + str(report_id)
                + "." + file_format
            )

            return send_file(
                BytesIO(content),
                mimetype=mime,
                as_attachment=True,
                download_name=filename,
                max_age=0
            )

        return execute(operation)
