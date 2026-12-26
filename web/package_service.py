
from sqlalchemy import text

from web.postgres_db import get_engine
from web.gs1_parser import (
    validate_gtin,
    parse_gs1_datamatrix,
    BarcodeError
)


class PackageError(ValueError):
    pass


def single_product(rows):

    if len(rows) > 1:
        raise PackageError("Ambiguous product match.")

    return dict(rows[0]) if rows else None


def resolve_product_by_gtin(conn, gtin, for_update=False):

    if not validate_gtin(gtin):
        raise PackageError("Invalid GTIN.")

    sql = """
        SELECT
            product_id,
            name,
            barcode,
            stock_quantity,
            supplier_id
        FROM public.products
        WHERE is_active = TRUE
          AND length(trim(barcode)) IN (8, 12, 13, 14)
          AND trim(barcode) ~ '^[0-9]+$'
          AND lpad(trim(barcode), 14, '0') = :gtin
        ORDER BY product_id
    """

    if for_update:
        sql += " FOR UPDATE"

    rows = conn.execute(
        text(sql),
        {"gtin": gtin}
    ).mappings().all()

    return single_product(rows)


def resolve_product_by_barcode(conn, barcode):

    rows = conn.execute(text("""
        SELECT
            product_id,
            name,
            barcode,
            stock_quantity,
            supplier_id
        FROM public.products
        WHERE is_active = TRUE
          AND trim(barcode) = :barcode
        ORDER BY product_id
    """), {
        "barcode": barcode
    }).mappings().all()

    product = single_product(rows)

    if product is not None:
        return product

    if len(barcode) in {8, 12, 13, 14}:

        gtin = barcode.zfill(14)

        if validate_gtin(gtin):
            return resolve_product_by_gtin(conn, gtin)

    return None


def scan_product(raw):

    if not isinstance(raw, str) or not raw.strip():
        raise BarcodeError("Empty scan.")

    raw = raw.strip(" \r\n\t")

    with get_engine().connect() as conn:

        if (
            raw.isascii()
            and raw.isdigit()
            and len(raw) in {8, 12, 13, 14}
        ):

            product = resolve_product_by_barcode(conn, raw)

            return {
                "scan_type": "barcode",
                "matched": product is not None,
                "product": product,
                "package": None
            }

        package = parse_gs1_datamatrix(raw)

        product = resolve_product_by_gtin(
            conn, package["gtin"]
        )

        record = conn.execute(text("""
            SELECT package_id, product_id, status,
                   lot_number, expiry_date
            FROM public.product_packages
            WHERE gtin = :gtin
              AND serial_number = :serial
        """), {
            "gtin": package["gtin"],
            "serial": package["serial_number"]
        }).mappings().one_or_none()

        registered = None

        if record is not None:

            registered = dict(record)
            registered["expiry_date"] = record["expiry_date"].isoformat()

            registered["data_mismatch"] = (
                record["lot_number"] != package["lot_number"]
                or registered["expiry_date"] != package["expiry_date"]
            )

        return {
            "scan_type": "datamatrix",
            "matched": product is not None,
            "product": product,
            "package": package,
            "registered_package": registered
        }



def require_package_admin(conn, user_id):

    if type(user_id) is not int or user_id <= 0:
        raise PermissionError("Invalid user.")

    user = conn.execute(text("""
        SELECT user_id, role
        FROM public.users
        WHERE user_id = :user_id
          AND is_active = TRUE
        FOR SHARE
    """), {
        "user_id": user_id
    }).mappings().one_or_none()

    if user is None or user["role"] != "admin":
        raise PermissionError("Administrator required.")


def register_existing_package(conn, raw, user_id):

    from datetime import date

    if not conn.in_transaction():
        raise PackageError("Explicit transaction required.")

    database = conn.execute(
        text("SELECT current_database()")
    ).scalar_one()

    if database != "pharmacy_test":
        raise PackageError("Package writes are in test mode.")

    require_package_admin(conn, user_id)

    package = parse_gs1_datamatrix(raw)

    product = resolve_product_by_gtin(
        conn,
        package["gtin"],
        for_update=True
    )

    if product is None:
        raise PackageError("No matching product.")

    expiry = date.fromisoformat(package["expiry_date"])

    today = conn.execute(
        text("SELECT CURRENT_DATE")
    ).scalar_one()

    if expiry < today:
        raise PackageError("Expired package cannot be registered as available.")

    existing = conn.execute(text("""
        SELECT package_id
        FROM public.product_packages
        WHERE gtin = :gtin
          AND serial_number = :serial
    """), {
        "gtin": package["gtin"],
        "serial": package["serial_number"]
    }).scalar_one_or_none()

    if existing is not None:
        raise PackageError("Package already registered.")

    tracked = conn.execute(text("""
        SELECT COUNT(*)
        FROM public.product_packages
        WHERE product_id = :product_id
          AND status IN (
              'in_stock',
              'reserved',
              'quarantined'
          )
    """), {
        "product_id": product["product_id"]
    }).scalar_one()

    if tracked >= product["stock_quantity"]:
        raise PackageError("No untracked stock available.")

    with conn.begin_nested():

        package_id = conn.execute(text("""
            INSERT INTO public.product_packages (
                product_id,
                gtin,
                serial_number,
                lot_number,
                expiry_date,
                status,
                supplier_id,
                registered_by
            )
            VALUES (
                :product_id,
                :gtin,
                :serial,
                :lot,
                :expiry,
                'in_stock',
                :supplier_id,
                :user_id
            )
            ON CONFLICT (gtin, serial_number)
            DO NOTHING
            RETURNING package_id
        """), {
            "product_id": product["product_id"],
            "gtin": package["gtin"],
            "serial": package["serial_number"],
            "lot": package["lot_number"],
            "expiry": expiry,
            "supplier_id": product["supplier_id"],
            "user_id": user_id
        }).scalar_one_or_none()

        if package_id is None:
            raise PackageError("Package already registered.")

        conn.execute(text("""
            INSERT INTO public.product_package_events (
                package_id,
                event_type,
                from_status,
                to_status,
                user_id
            )
            VALUES (
                :package_id,
                'register_existing',
                NULL,
                'in_stock',
                :user_id
            )
        """), {
            "package_id": package_id,
            "user_id": user_id
        })

    return {
        "success": True,
        "package_id": package_id,
        "product_id": product["product_id"],
        "stock_quantity": product["stock_quantity"],
        "tracked_packages": tracked + 1,
        "status": "in_stock"
    }


def register_package(raw, user_id):

    with get_engine().begin() as conn:
        return register_existing_package(
            conn, raw, user_id
        )



def receive_incoming_package(conn, raw, user_id, supplier_id=None):

    from datetime import date

    if not conn.in_transaction():
        raise PackageError("Explicit transaction required.")

    database = conn.execute(
        text("SELECT current_database()")
    ).scalar_one()

    if database != "pharmacy_test":
        raise PackageError("Package writes are in test mode.")

    require_package_admin(conn, user_id)

    package = parse_gs1_datamatrix(raw)

    product = resolve_product_by_gtin(
        conn, package["gtin"], for_update=True
    )

    if product is None:
        raise PackageError("No matching product.")

    expiry = date.fromisoformat(package["expiry_date"])

    today = conn.execute(
        text("SELECT CURRENT_DATE")
    ).scalar_one()

    if expiry < today:
        raise PackageError("Expired package cannot be received as available.")

    if supplier_id is None:
        supplier_id = product["supplier_id"]

    if supplier_id is not None:

        if type(supplier_id) is not int or supplier_id <= 0:
            raise PackageError("Invalid supplier.")

        exists = conn.execute(text("""
            SELECT EXISTS (
                SELECT 1
                FROM public.suppliers
                WHERE supplier_id = :id
            )
        """), {
            "id": supplier_id
        }).scalar_one()

        if not exists:
            raise PackageError("Supplier not found.")

    with conn.begin_nested():

        package_id = conn.execute(text("""
            INSERT INTO public.product_packages (
                product_id,
                gtin,
                serial_number,
                lot_number,
                expiry_date,
                status,
                supplier_id,
                registered_by
            )
            VALUES (
                :product_id,
                :gtin,
                :serial,
                :lot,
                :expiry,
                'in_stock',
                :supplier_id,
                :user_id
            )
            ON CONFLICT (gtin, serial_number)
            DO NOTHING
            RETURNING package_id
        """), {
            "product_id": product["product_id"],
            "gtin": package["gtin"],
            "serial": package["serial_number"],
            "lot": package["lot_number"],
            "expiry": expiry,
            "supplier_id": supplier_id,
            "user_id": user_id
        }).scalar_one_or_none()

        if package_id is None:
            raise PackageError("Package already registered.")

        new_stock = conn.execute(text("""
            UPDATE public.products
            SET stock_quantity = stock_quantity + 1
            WHERE product_id = :id
            RETURNING stock_quantity
        """), {
            "id": product["product_id"]
        }).scalar_one()

        movement_id = conn.execute(text("""
            INSERT INTO public.stock_movements (
                product_id,
                movement_type,
                quantity,
                movement_date,
                user_id,
                description
            )
            VALUES (
                :product_id,
                'stock_in',
                1,
                CURRENT_TIMESTAMP,
                :user_id,
                :description
            )
            RETURNING movement_id
        """), {
            "product_id": product["product_id"],
            "user_id": user_id,
            "description": (
                "GS1 stock receipt: "
                + package["serial_number"]
            )
        }).scalar_one()

        conn.execute(text("""
            INSERT INTO public.product_package_events (
                package_id,
                event_type,
                from_status,
                to_status,
                user_id,
                stock_movement_id
            )
            VALUES (
                :package_id,
                'receive',
                NULL,
                'in_stock',
                :user_id,
                :movement_id
            )
        """), {
            "package_id": package_id,
            "user_id": user_id,
            "movement_id": movement_id
        })

    return {
        "success": True,
        "package_id": package_id,
        "product_id": product["product_id"],
        "stock_movement_id": movement_id,
        "previous_stock": product["stock_quantity"],
        "new_stock": new_stock,
        "status": "in_stock"
    }


def receive_package(raw, user_id, supplier_id=None):

    with get_engine().begin() as conn:

        return receive_incoming_package(
            conn, raw, user_id, supplier_id
        )



PACKAGE_STATUSES = {
    "in_stock",
    "reserved",
    "sold",
    "returned_to_supplier",
    "quarantined"
}


def serialize_package_row(row):

    from datetime import date

    return {
        key: value.isoformat()
        if isinstance(value, date)
        else value
        for key, value in dict(row).items()
    }


def require_package_test_database(conn):

    database = conn.execute(
        text("SELECT current_database()")
    ).scalar_one()

    if database != "pharmacy_test":
        raise PackageError("Package module is in test mode.")


def list_packages(status=None, product_id=None, limit=100, offset=0):

    if status is not None and status not in PACKAGE_STATUSES:
        raise PackageError("Invalid package status.")

    if product_id is not None and (
        type(product_id) is not int or product_id <= 0
    ):
        raise PackageError("Invalid product ID.")

    if not 1 <= limit <= 100 or offset < 0:
        raise PackageError("Invalid pagination.")

    filters = []
    params = {"limit": limit, "offset": offset}

    if status is not None:
        filters.append("pp.status = :status")
        params["status"] = status

    if product_id is not None:
        filters.append("pp.product_id = :product_id")
        params["product_id"] = product_id

    sql = """
        SELECT
            pp.*,
            p.name AS product_name,
            s.name AS supplier_name
        FROM public.product_packages pp
        JOIN public.products p
            ON p.product_id = pp.product_id
        LEFT JOIN public.suppliers s
            ON s.supplier_id = pp.supplier_id
    """

    if filters:
        sql += " WHERE " + " AND ".join(filters)

    sql += """
        ORDER BY pp.package_id DESC
        LIMIT :limit OFFSET :offset
    """

    with get_engine().connect() as conn:

        require_package_test_database(conn)

        rows = conn.execute(
            text(sql), params
        ).mappings().all()

    return [serialize_package_row(row) for row in rows]


def get_package_detail(package_id):

    with get_engine().connect() as conn:

        require_package_test_database(conn)

        package = conn.execute(text("""
            SELECT pp.*, p.name AS product_name,
                   p.price::text AS unit_price,
                   p.category AS product_category
            FROM public.product_packages pp
            JOIN public.products p
                ON p.product_id = pp.product_id
            WHERE pp.package_id = :id
        """), {
            "id": package_id
        }).mappings().one_or_none()

        if package is None:
            return None

        events = conn.execute(text("""
            SELECT *
            FROM public.product_package_events
            WHERE package_id = :id
            ORDER BY event_id DESC
            LIMIT 200
        """), {
            "id": package_id
        }).mappings().all()

        return {
            "package": serialize_package_row(package),
            "events": [
                serialize_package_row(row)
                for row in events
            ]
        }



def return_package_to_supplier(
    conn, package_id, supplier_id, reason, user_id
):

    if not conn.in_transaction():
        raise PackageError("Explicit transaction required.")

    require_package_test_database(conn)
    require_package_admin(conn, user_id)

    if type(package_id) is not int or package_id <= 0:
        raise PackageError("Invalid package ID.")

    if type(supplier_id) is not int or supplier_id <= 0:
        raise PackageError("Invalid supplier.")

    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 255:
        raise PackageError("Return reason is required.")

    reason = reason.strip()

    product_id = conn.execute(text("""
        SELECT product_id
        FROM public.product_packages
        WHERE package_id = :id
    """), {"id": package_id}).scalar_one_or_none()

    if product_id is None:
        raise PackageError("Package not found.")

    product = conn.execute(text("""
        SELECT stock_quantity
        FROM public.products
        WHERE product_id = :id
        FOR UPDATE
    """), {"id": product_id}).mappings().one()

    package = conn.execute(text("""
        SELECT package_id, product_id, status, serial_number
        FROM public.product_packages
        WHERE package_id = :id
        FOR UPDATE
    """), {"id": package_id}).mappings().one()

    if package["product_id"] != product_id:
        raise PackageError("Package product changed.")

    if package["status"] != "in_stock":
        raise PackageError("Package not available for supplier return.")

    if product["stock_quantity"] <= 0:
        raise PackageError("Insufficient stock.")

    supplier_exists = conn.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM public.suppliers
            WHERE supplier_id = :id
        )
    """), {"id": supplier_id}).scalar_one()

    if not supplier_exists:
        raise PackageError("Supplier not found.")

    with conn.begin_nested():

        new_stock = conn.execute(text("""
            UPDATE public.products
            SET stock_quantity = stock_quantity - 1
            WHERE product_id = :id AND stock_quantity > 0
            RETURNING stock_quantity
        """), {"id": product_id}).scalar_one()

        conn.execute(text("""
            UPDATE public.product_packages
            SET status = 'returned_to_supplier',
                updated_at = CURRENT_TIMESTAMP
            WHERE package_id = :id
        """), {"id": package_id})

        movement_id = conn.execute(text("""
            INSERT INTO public.stock_movements (
                product_id, movement_type, quantity,
                movement_date, user_id, description
            )
            VALUES (
                :product_id, 'supplier_return', -1,
                CURRENT_TIMESTAMP, :user_id, :description
            )
            RETURNING movement_id
        """), {
            "product_id": product_id,
            "user_id": user_id,
            "description": "GS1 supplier return: " + package["serial_number"]
        }).scalar_one()

        return_id = conn.execute(text("""
            INSERT INTO public.supplier_returns (
                package_id, supplier_id, stock_movement_id,
                reason, returned_by
            )
            VALUES (
                :package_id, :supplier_id, :movement_id,
                :reason, :user_id
            )
            RETURNING return_id
        """), {
            "package_id": package_id,
            "supplier_id": supplier_id,
            "movement_id": movement_id,
            "reason": reason,
            "user_id": user_id
        }).scalar_one()

        conn.execute(text("""
            INSERT INTO public.product_package_events (
                package_id, event_type, from_status,
                to_status, user_id, stock_movement_id, note
            )
            VALUES (
                :package_id, 'return_to_supplier', 'in_stock',
                'returned_to_supplier', :user_id, :movement_id, :reason
            )
        """), {
            "package_id": package_id,
            "movement_id": movement_id,
            "user_id": user_id,
            "reason": reason
        })

    return {
        "success": True,
        "return_id": return_id,
        "package_id": package_id,
        "stock_movement_id": movement_id,
        "previous_stock": product["stock_quantity"],
        "new_stock": new_stock,
        "status": "returned_to_supplier"
    }


def return_package(package_id, supplier_id, reason, user_id):

    with get_engine().begin() as conn:
        return return_package_to_supplier(
            conn, package_id, supplier_id, reason, user_id
        )


def list_supplier_returns():

    with get_engine().connect() as conn:

        require_package_test_database(conn)

        rows = conn.execute(text("""
            SELECT sr.*, p.name AS product_name,
                   pp.gtin, pp.serial_number, pp.lot_number,
                   s.name AS supplier_name
            FROM public.supplier_returns sr
            JOIN public.product_packages pp
                ON pp.package_id = sr.package_id
            JOIN public.products p
                ON p.product_id = pp.product_id
            JOIN public.suppliers s
                ON s.supplier_id = sr.supplier_id
            ORDER BY sr.return_id DESC
            LIMIT 100
        """)).mappings().all()

    return [serialize_package_row(row) for row in rows]



def lock_package_inventory(conn, package_id):

    if type(package_id) is not int or package_id <= 0:
        raise PackageError("Invalid package ID.")

    product_id = conn.execute(text("""
        SELECT product_id
        FROM public.product_packages
        WHERE package_id = :id
    """), {"id": package_id}).scalar_one_or_none()

    if product_id is None:
        raise PackageError("Package not found.")

    product = conn.execute(text("""
        SELECT product_id, stock_quantity
        FROM public.products
        WHERE product_id = :id
        FOR UPDATE
    """), {"id": product_id}).mappings().one()

    package = conn.execute(text("""
        SELECT *
        FROM public.product_packages
        WHERE package_id = :id
        FOR UPDATE
    """), {"id": package_id}).mappings().one()

    if package["product_id"] != product_id:
        raise PackageError("Package product changed.")

    return product, package


def create_package_reservation(
    conn, package_id, customer_id, user_id,
    due_date=None, note=None
):

    from datetime import date

    if not conn.in_transaction():
        raise PackageError("Explicit transaction required.")

    require_package_test_database(conn)
    require_package_admin(conn, user_id)

    if type(customer_id) is not int or customer_id <= 0:
        raise PackageError("Invalid customer.")

    if note is not None and (
        not isinstance(note, str) or len(note) > 255
    ):
        raise PackageError("Invalid reservation note.")

    today = conn.execute(
        text("SELECT CURRENT_DATE")
    ).scalar_one()

    if due_date:

        try:
            due_date = date.fromisoformat(due_date)
        except (TypeError, ValueError):
            raise PackageError("Invalid delivery date.")

        if due_date < today:
            raise PackageError("Delivery date cannot be in the past.")

    else:
        due_date = None

    customer = conn.execute(text("""
        SELECT customer_id
        FROM public.customers
        WHERE customer_id = :id
        FOR SHARE
    """), {"id": customer_id}).scalar_one_or_none()

    if customer is None:
        raise PackageError("Customer not found.")

    product, package = lock_package_inventory(conn, package_id)

    if package["status"] != "in_stock":
        raise PackageError("Package is not available for reservation.")

    if package["expiry_date"] < today:
        raise PackageError("Expired package.")

    if product["stock_quantity"] <= 0:
        raise PackageError("Insufficient stock.")

    tracked = conn.execute(text("""
        SELECT COUNT(*)
        FROM public.product_packages
        WHERE product_id = :id
          AND status IN ('in_stock', 'reserved', 'quarantined')
    """), {"id": product["product_id"]}).scalar_one()

    if tracked > product["stock_quantity"]:
        raise PackageError("Package stock reconciliation required.")

    with conn.begin_nested():

        reservation_id = conn.execute(text("""
            INSERT INTO public.package_reservations (
                package_id, customer_id, status,
                due_date, note, reserved_by
            )
            VALUES (
                :package_id, :customer_id, 'active',
                :due_date, :note, :user_id
            )
            ON CONFLICT DO NOTHING
            RETURNING reservation_id
        """), {
            "package_id": package_id,
            "customer_id": customer_id,
            "due_date": due_date,
            "note": note,
            "user_id": user_id
        }).scalar_one_or_none()

        if reservation_id is None:
            raise PackageError("Active reservation already exists.")

        conn.execute(text("""
            UPDATE public.product_packages
            SET status = 'reserved',
                updated_at = CURRENT_TIMESTAMP
            WHERE package_id = :id
        """), {"id": package_id})

        conn.execute(text("""
            INSERT INTO public.product_package_events (
                package_id, event_type, from_status,
                to_status, user_id, note
            )
            VALUES (
                :id, 'reserve', 'in_stock',
                'reserved', :user_id, :note
            )
        """), {
            "id": package_id,
            "user_id": user_id,
            "note": note
        })

    return {
        "success": True,
        "reservation_id": reservation_id,
        "package_id": package_id,
        "stock_quantity": product["stock_quantity"],
        "status": "reserved"
    }


def cancel_package_reservation(conn, reservation_id, user_id):

    if not conn.in_transaction():
        raise PackageError("Explicit transaction required.")

    require_package_test_database(conn)
    require_package_admin(conn, user_id)

    package_id = conn.execute(text("""
        SELECT package_id
        FROM public.package_reservations
        WHERE reservation_id = :id
    """), {"id": reservation_id}).scalar_one_or_none()

    if package_id is None:
        raise PackageError("Reservation not found.")

    product, package = lock_package_inventory(conn, package_id)

    reservation = conn.execute(text("""
        SELECT *
        FROM public.package_reservations
        WHERE reservation_id = :id
        FOR UPDATE
    """), {"id": reservation_id}).mappings().one()

    if reservation["status"] != "active":
        raise PackageError("Reservation is no longer active.")

    if package["status"] != "reserved":
        raise PackageError("Invalid package status.")

    today = conn.execute(
        text("SELECT CURRENT_DATE")
    ).scalar_one()

    new_status = (
        "quarantined"
        if package["expiry_date"] < today
        else "in_stock"
    )

    with conn.begin_nested():

        conn.execute(text("""
            UPDATE public.package_reservations
            SET status = 'cancelled',
                closed_at = CURRENT_TIMESTAMP,
                closed_by = :user_id
            WHERE reservation_id = :id
        """), {
            "user_id": user_id,
            "id": reservation_id
        })

        conn.execute(text("""
            UPDATE public.product_packages
            SET status = :status,
                updated_at = CURRENT_TIMESTAMP
            WHERE package_id = :id
        """), {
            "status": new_status,
            "id": package_id
        })

        conn.execute(text("""
            INSERT INTO public.product_package_events (
                package_id, event_type, from_status,
                to_status, user_id
            )
            VALUES (
                :id, 'release', 'reserved',
                :status, :user_id
            )
        """), {
            "id": package_id,
            "status": new_status,
            "user_id": user_id
        })

    return {
        "success": True,
        "reservation_id": reservation_id,
        "package_id": package_id,
        "status": new_status,
        "stock_quantity": product["stock_quantity"]
    }


def reserve_package(package_id, customer_id, user_id, due_date=None, note=None):

    with get_engine().begin() as conn:

        return create_package_reservation(
            conn, package_id, customer_id,
            user_id, due_date, note
        )


def release_reservation(reservation_id, user_id):

    with get_engine().begin() as conn:

        return cancel_package_reservation(
            conn, reservation_id, user_id
        )


def list_reservations():

    with get_engine().connect() as conn:

        require_package_test_database(conn)

        rows = conn.execute(text("""
            SELECT r.*,
                   p.name AS product_name,
                   p.product_id,
                   p.price::text AS unit_price,
                   p.category AS product_category,
                   pp.serial_number,
                   c.first_name || ' ' || c.last_name AS customer_name
            FROM public.package_reservations r
            JOIN public.product_packages pp
                ON pp.package_id = r.package_id
            JOIN public.products p
                ON p.product_id = pp.product_id
            JOIN public.customers c
                ON c.customer_id = r.customer_id
            ORDER BY r.reservation_id DESC
            LIMIT 100
        """)).mappings().all()

    return [serialize_package_row(row) for row in rows]
