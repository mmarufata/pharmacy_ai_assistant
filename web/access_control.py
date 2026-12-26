from flask import (
    request, session, jsonify, g
)

from web.auth_service import get_authenticated_user
from web.auth_routes import valid_csrf
from web.permission_service import endpoint_allowed


ALL_ROLES = {"admin", "pharmacist", "staff"}
CLINICAL_ROLES = {"admin", "pharmacist"}
ADMIN_ONLY = {"admin"}


PERMISSIONS = {

    "get_audit_history": ADMIN_ONLY,
    "get_query_history": ALL_ROLES,


    "get_staff": ADMIN_ONLY,
    "get_user_permissions_api": ADMIN_ONLY,
    "preview_integration_api": ADMIN_ONLY,
    "apply_integration_api": ADMIN_ONLY,
    "get_integrations_api": ADMIN_ONLY,
    "get_integration_detail_api": ADMIN_ONLY,
    "export_integration_api": ADMIN_ONLY,
    "save_user_permissions_api": ADMIN_ONLY,
    "add_staff": ADMIN_ONLY,
    "edit_staff": ADMIN_ONLY,
    "change_staff_status": ADMIN_ONLY,

    "get_products": ALL_ROLES,
    "get_categories": ALL_ROLES,
    "get_suppliers": ALL_ROLES,

    "add_product": CLINICAL_ROLES,
    "update_product": CLINICAL_ROLES,
    "delete_product": ADMIN_ONLY,

    "get_sales": ALL_ROLES,
    "create_sale": ALL_ROLES,
    "refund_sale": CLINICAL_ROLES,

    "get_customers": ALL_ROLES,
    "add_customer": ALL_ROLES,
    "update_customer": ALL_ROLES,
    "delete_customer": ADMIN_ONLY,

    "get_prescriptions": ALL_ROLES,
    "get_prescription_details": ALL_ROLES,
    "add_prescription": ALL_ROLES,
    "complete_prescription": CLINICAL_ROLES,
    "cancel_prescription": CLINICAL_ROLES,

    "get_daily_report": CLINICAL_ROLES,
    "get_range_report": CLINICAL_ROLES,

    "query": CLINICAL_ROLES,
    "stock_analysis": CLINICAL_ROLES,

    "get_settings": ALL_ROLES,
    "save_settings": ADMIN_ONLY,
    "download_management_report": ADMIN_ONLY,
    "generate_management_report": ADMIN_ONLY,
    "generate_ai_report": ADMIN_ONLY,

    "scan_package": ADMIN_ONLY,
    "register_existing_package_api": ADMIN_ONLY,
    "receive_package_api": ADMIN_ONLY,
    "get_packages": ADMIN_ONLY,
    "get_package_detail_api": ADMIN_ONLY,
    "return_package_api": ADMIN_ONLY,
    "get_supplier_returns_api": ADMIN_ONLY,
    "reserve_package_api": ADMIN_ONLY,
    "release_reservation_api": ADMIN_ONLY,
    "get_reservations_api": ADMIN_ONLY,
    "get_ai_report_history": ADMIN_ONLY,
    "get_ai_report_detail": ADMIN_ONLY,
    "download_ai_report": ADMIN_ONLY,
    "get_management_report": ADMIN_ONLY,
    "get_report_history": ADMIN_ONLY,
}


def register_access_control(app):

    @app.before_request
    def enforce_access_control():

        if not request.path.startswith("/api/"):
            return None

        if request.endpoint in {
            "auth.login",
            "auth.logout",
            "auth.csrf_token",
            "auth.current_user"
        }:
            return None

        if request.endpoint is None:
            return None

        user = get_authenticated_user(
            session.get("user_id")
        )

        if user is None:

            session.pop("user_id", None)

            return jsonify({
                "success": False,
                "message": "Authentication required."
            }), 401

        context = request.headers.get("X-Login-Context")

        if context is not None and (
            not session.get("login_context")
            or context != session.get("login_context")
        ):
            return jsonify({
                "success": False,
                "message": "Session changed."
            }), 409

        g.current_user = user

        allowed = PERMISSIONS.get(
            request.endpoint,
            set()
        )

        if user["role"] not in allowed:

            return jsonify({
                "success": False,
                "message": "Permission denied."
            }), 403

        if not endpoint_allowed(user, request.endpoint):

            return jsonify({
                "success": False,
                "message": "Bu islem icin kisisel yetkiniz bulunmuyor."
            }), 403

        if request.method not in {
            "GET", "HEAD", "OPTIONS"
        }:

            if not valid_csrf():

                return jsonify({
                    "success": False,
                    "message": "Invalid security token."
                }), 403

        return None
