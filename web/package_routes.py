
from flask import jsonify, request, g, current_app

from web.postgres_db import get_engine
from web.gs1_parser import BarcodeError

from web.package_service import (
    PackageError,
    scan_product,
    register_package,
    receive_package,
    list_packages,
    get_package_detail,
    return_package,
    list_supplier_returns,
    reserve_package,
    release_reservation,
    list_reservations
)


def register_package_routes(app):

    def respond(payload, status=200):

        response = jsonify(payload)
        response.headers["Cache-Control"] = "no-store"

        return response, status


    def execute(operation):

        try:

            if get_engine().url.database != "pharmacy_test":
                return respond({
                    "success": False,
                    "message": "Karekod modulu test asamasinda."
                }, 503)

            return operation()

        except PermissionError:

            return respond({
                "success": False,
                "message": "Yonetici yetkisi gerekli."
            }, 403)

        except (BarcodeError, PackageError) as exc:

            message = str(exc)

            status = 409 if any(
                keyword in message.lower()
                for keyword in (
                    "already registered",
                    "ambiguous",
                    "no untracked stock"
                )
            ) else 400

            return respond({
                "success": False,
                "message": message
            }, status)

        except Exception:

            current_app.logger.exception("Package API error")

            return respond({
                "success": False,
                "message": "Karekod islemi tamamlanamadi."
            }, 500)


    def scan_data():

        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            raise PackageError("Invalid request.")

        raw = data.get("barcode")

        if (
            not isinstance(raw, str)
            or not raw.strip()
            or len(raw) > 512
        ):
            raise BarcodeError("Invalid barcode input.")

        return data, raw


    def integer_arg(name, default=None):

        value = request.args.get(name)

        if value is None:
            return default

        try:
            return int(value)

        except ValueError:
            raise PackageError("Invalid numeric parameter.")


    @app.post("/api/packages/scan")
    def scan_package():

        def operation():

            _, raw = scan_data()

            return respond({
                "success": True,
                **scan_product(raw)
            })

        return execute(operation)


    @app.post("/api/packages/register")
    def register_existing_package_api():

        def operation():

            _, raw = scan_data()

            result = register_package(
                raw,
                g.current_user["user_id"]
            )

            return respond(result, 201)

        return execute(operation)


    @app.post("/api/packages/receive")
    def receive_package_api():

        def operation():

            data, raw = scan_data()

            result = receive_package(
                raw,
                g.current_user["user_id"],
                data.get("supplier_id")
            )

            return respond(result, 201)

        return execute(operation)


    @app.get("/api/packages")
    def get_packages():

        def operation():

            packages = list_packages(
                status=request.args.get("status") or None,
                product_id=integer_arg("product_id"),
                limit=integer_arg("limit", 100),
                offset=integer_arg("offset", 0)
            )

            return respond({
                "success": True,
                "packages": packages
            })

        return execute(operation)


    @app.get("/api/packages/<int:package_id>")
    def get_package_detail_api(package_id):

        def operation():

            result = get_package_detail(package_id)

            if result is None:
                return respond({
                    "success": False,
                    "message": "Kutu bulunamadi."
                }, 404)

            return respond({
                "success": True,
                **result
            })

        return execute(operation)



    @app.post("/api/packages/<int:package_id>/return-to-supplier")
    def return_package_api(package_id):

        def operation():

            data = request.get_json(silent=True)

            if not isinstance(data, dict):
                raise PackageError("Invalid return request.")

            result = return_package(
                package_id,
                data.get("supplier_id"),
                data.get("reason"),
                g.current_user["user_id"]
            )

            return respond(result, 201)

        return execute(operation)


    @app.get("/api/supplier-returns")
    def get_supplier_returns_api():

        def operation():

            return respond({
                "success": True,
                "returns": list_supplier_returns()
            })

        return execute(operation)



    @app.post("/api/packages/<int:package_id>/reserve")
    def reserve_package_api(package_id):

        def operation():

            data = request.get_json(silent=True)

            if not isinstance(data, dict):
                raise PackageError("Invalid reservation request.")

            result = reserve_package(
                package_id,
                data.get("customer_id"),
                g.current_user["user_id"],
                data.get("due_date"),
                data.get("note")
            )

            return respond(result, 201)

        return execute(operation)


    @app.post("/api/package-reservations/<int:reservation_id>/release")
    def release_reservation_api(reservation_id):

        return execute(
            lambda: respond(
                release_reservation(
                    reservation_id,
                    g.current_user["user_id"]
                )
            )
        )


    @app.get("/api/package-reservations")
    def get_reservations_api():

        return execute(
            lambda: respond({
                "success": True,
                "reservations": list_reservations()
            })
        )
