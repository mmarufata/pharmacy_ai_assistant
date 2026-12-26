
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import text

from web.postgres_db import get_engine


class PrescriptionError(Exception):

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def money(value):
    return Decimal(value).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )


def positive_int(value):
    if type(value) is not int or not 0 < value <= 2147483647:
        raise PrescriptionError("Gecersiz sayisal deger.")
    return value


def protect_database(conn):

    db = conn.execute(text(
        "SELECT current_database()"
    )).scalar_one()

    if db != "pharmacy_test":
        raise PrescriptionError(
            "Recete yazma islemi sadece test DB icin acik.",
            403
        )

    conn.execute(text(
        "SET LOCAL lock_timeout = '5s'"
    ))

    conn.execute(text("""
        LOCK TABLE
            public.prescriptions,
            public.prescription_items,
            public.sale_items,
            public.stock_movements
        IN SHARE ROW EXCLUSIVE MODE
    """))


def validate_user(conn, user_id, allow_staff=False):

    exists = conn.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM public.users
            WHERE user_id = :id
              AND is_active = TRUE
              AND (
                  role IN ('admin', 'pharmacist')
                  OR (:allow_staff AND role = 'staff')
              )
        )
    """), {"id": user_id, "allow_staff": allow_staff}).scalar_one()

    if not exists:
        raise PrescriptionError(
            "Yetkisiz kullanici.", 403
        )


def get_product(conn, product_id, quantity):

    product = conn.execute(text("""
        SELECT product_id, name, category,
               stock_quantity, price,
               expiry_date, is_active
        FROM public.products
        WHERE product_id = :id
        FOR UPDATE
    """), {"id": product_id}).mappings().first()

    if not product or not product["is_active"]:
        raise PrescriptionError("Urun aktif degil.", 409)

    if product["category"] != "Re\u00e7eteli \u0130la\u00e7":
        raise PrescriptionError(
            "Sadece receteli ilaclar secilebilir."
        )

    if (
        product["expiry_date"] is None
        or product["expiry_date"] < date.today()
    ):
        raise PrescriptionError(
            "Ilacin son kullanma tarihi uygun degil.", 409
        )

    if product["stock_quantity"] < quantity:
        raise PrescriptionError("Yetersiz stok.", 409)

    from web.package_inventory import tracked_count

    if product["stock_quantity"] - tracked_count(conn, product_id) < quantity:
        raise PrescriptionError(
            "Takip edilen veya emanet kutular karekod olmadan kullanilamaz.",
            409
        )

    return product


def list_prescriptions(current_user):

    with get_engine().connect() as conn:

        rows = conn.execute(text("""
            SELECT
                p.prescription_id AS id,
                p.prescription_id,
                p.prescription_status AS status,
                p.customer_id,
                p.user_id,
                CONCAT(u.first_name, ' ', u.last_name)
                    AS created_by_name,
                CONCAT(
                    c.first_name, ' ', c.last_name
                ) AS customer_name,
                p.sgk_status,
                p.prescription_date,
                COUNT(i.prescription_item_id) AS item_count,
                COALESCE(SUM(i.quantity), 0) AS quantity,
                COALESCE(
                    SUM(i.quantity * i.unit_price), 0
                ) AS total_amount,
                COALESCE(
                    SUM(i.sgk_covered_amount), 0
                ) AS sgk_amount,
                COALESCE(
                    SUM(i.patient_copay), 0
                ) AS patient_copay,
                COALESCE(
                    SUM(i.price_difference), 0
                ) AS price_difference
            FROM public.prescriptions p
            JOIN public.customers c
              ON c.customer_id = p.customer_id
            JOIN public.users u
              ON u.user_id = p.user_id
            LEFT JOIN public.prescription_items i
              ON i.prescription_id = p.prescription_id
            WHERE (
                :view_all OR p.user_id = :viewer_id
            )
            GROUP BY
                p.prescription_id,
                u.first_name,
                u.last_name,
                c.first_name,
                c.last_name
            ORDER BY
                p.prescription_date DESC,
                p.prescription_id DESC
        """), {
            "view_all": current_user["role"] in (
                "admin", "pharmacist"
            ),
            "viewer_id": current_user["user_id"]
        }).mappings().all()

        result = []

        for row in rows:
            item = dict(row)
            item["can_process"] = (
                current_user["role"] in ("admin", "pharmacist")
                and item["status"] == "pending"
                and item["prescription_id"]
                not in LEGACY_PRESCRIPTION_IDS
            )

            item["prescription_date"] = (
                item["prescription_date"].isoformat()
            )
            result.append(item)

        return result


def get_prescription_items(prescription_id, current_user):

    with get_engine().connect() as conn:

        exists = conn.execute(text("""
            SELECT EXISTS (
                SELECT 1
                FROM public.prescriptions
                WHERE prescription_id = :id
                  AND (:view_all OR user_id = :viewer_id)
            )
        """), {
            "id": prescription_id,
            "view_all": current_user["role"] in (
                "admin", "pharmacist"
            ),
            "viewer_id": current_user["user_id"]
        }).scalar_one()

        if not exists:
            raise PrescriptionError(
                "Recete bulunamadi.", 404
            )

        rows = conn.execute(text("""
            SELECT i.*, p.name AS product_name
            FROM public.prescription_items i
            JOIN public.products p
              ON p.product_id = i.product_id
            WHERE i.prescription_id = :id
            ORDER BY i.prescription_item_id
        """), {"id": prescription_id}).mappings().all()

        return [dict(row) for row in rows]



def log_prescription_action(
    conn, user_id, prescription_id, action
):
    conn.execute(text("""
        INSERT INTO public.audit_logs (
            user_id,
            action_type,
            action_description
        )
        VALUES (
            :user_id,
            :action_type,
            :description
        )
    """), {
        "user_id": user_id,
        "action_type": action,
        "description": "Prescription #" + str(prescription_id)
    })


def create_prescription(data, user_id):

    if not isinstance(data, dict):
        raise PrescriptionError("Gecersiz istek.")

    customer_id = positive_int(data.get("customer_id"))
    user_id = positive_int(user_id)
    sgk_status = data.get("sgk_status")

    if sgk_status not in ("sgk_covered", "private"):
        raise PrescriptionError("Gecersiz SGK durumu.")

    items = data.get("items")

    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise PrescriptionError("Ilac listesi gecersiz.")

    quantities = {}

    for item in items:

        if not isinstance(item, dict):
            raise PrescriptionError("Gecersiz ilac kalemi.")

        product_id = positive_int(item.get("product_id"))
        quantity = positive_int(item.get("quantity"))

        if product_id in quantities:
            raise PrescriptionError(
                "Ayni ilac birden fazla eklenemez."
            )

        quantities[product_id] = quantity

    with get_engine().begin() as conn:

        protect_database(conn)
        validate_user(conn, user_id, allow_staff=True)

        customer = conn.execute(text("""
            SELECT insurance_status
            FROM public.customers
            WHERE customer_id = :id
            FOR SHARE
        """), {"id": customer_id}).mappings().first()

        if not customer:
            raise PrescriptionError("Musteri bulunamadi.", 404)

        if (
            sgk_status == "sgk_covered"
            and customer["insurance_status"] != "sgk"
        ):
            raise PrescriptionError(
                "Musterinin SGK sigortasi bulunmuyor."
            )

        prepared = []

        for product_id in sorted(quantities):

            quantity = quantities[product_id]

            product = get_product(
                conn, product_id, quantity
            )

            price = money(product["price"])
            total = money(price * quantity)

            if total > Decimal("9999999999.99"):
                raise PrescriptionError("Tutar siniri asildi.")

            covered = (
                money(total * Decimal("0.80"))
                if sgk_status == "sgk_covered"
                else Decimal("0.00")
            )

            prepared.append({
                "product_id": product_id,
                "quantity": quantity,
                "unit_price": price,
                "sgk_covered_amount": covered,
                "patient_copay": total - covered,
                "price_difference": Decimal("0.00")
            })

        prescription_id = conn.execute(text("""
            INSERT INTO public.prescriptions (
                prescription_status,
                customer_id,
                user_id,
                sgk_status,
                prescription_date
            )
            VALUES (
                'pending', :customer_id,
                :user_id, :sgk_status, CURRENT_DATE
            )
            RETURNING prescription_id
        """), {
            "customer_id": customer_id,
            "user_id": user_id,
            "sgk_status": sgk_status
        }).scalar_one()

        for item in prepared:

            item["prescription_id"] = prescription_id

            conn.execute(text("""
                INSERT INTO public.prescription_items (
                    prescription_id,
                    product_id,
                    quantity,
                    unit_price,
                    sgk_covered_amount,
                    patient_copay,
                    price_difference
                )
                VALUES (
                    :prescription_id,
                    :product_id,
                    :quantity,
                    :unit_price,
                    :sgk_covered_amount,
                    :patient_copay,
                    :price_difference
                )
            """), item)

        log_prescription_action(
            conn,
            user_id,
            prescription_id,
            "prescription_created"
        )

        return {
            "success": True,
            "prescription_id": prescription_id,
            "status": "pending"
        }


LEGACY_PRESCRIPTION_IDS = frozenset((1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60))


def change_prescription_status(
    prescription_id, target_status, user_id
):

    prescription_id = positive_int(prescription_id)

    if prescription_id in LEGACY_PRESCRIPTION_IDS:
        raise PrescriptionError(
            "Gecmis sentetik receteler degistirilemez.",
            409
        )

    user_id = positive_int(user_id)

    if target_status not in ("completed", "cancelled"):
        raise PrescriptionError("Gecersiz recete durumu.")

    with get_engine().begin() as conn:

        protect_database(conn)
        validate_user(conn, user_id)

        prescription = conn.execute(text("""
            SELECT prescription_status
            FROM public.prescriptions
            WHERE prescription_id = :id
            FOR UPDATE
        """), {"id": prescription_id}).mappings().first()

        if not prescription:
            raise PrescriptionError(
                "Recete bulunamadi.", 404
            )

        if prescription["prescription_status"] != "pending":
            raise PrescriptionError(
                "Sadece bekleyen receteler islenebilir.",
                409
            )

        if target_status == "completed":

            items = conn.execute(text("""
                SELECT product_id, SUM(quantity) AS quantity
                FROM public.prescription_items
                WHERE prescription_id = :id
                GROUP BY product_id
                ORDER BY product_id
            """), {"id": prescription_id}).mappings().all()

            if not items:
                raise PrescriptionError("Recete bos.", 409)

            for item in items:

                product_id = item["product_id"]
                quantity = int(item["quantity"])

                get_product(conn, product_id, quantity)

                conn.execute(text("""
                    UPDATE public.products
                    SET stock_quantity =
                        stock_quantity - :quantity
                    WHERE product_id = :product_id
                """), {
                    "quantity": quantity,
                    "product_id": product_id
                })

                conn.execute(text("""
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
                        'sale',
                        :quantity,
                        CURRENT_TIMESTAMP,
                        :user_id,
                        :description
                    )
                """), {
                    "product_id": product_id,
                    "quantity": -quantity,
                    "user_id": user_id,
                    "description":
                        "Prescription #" + str(prescription_id)
                })

        conn.execute(text("""
            UPDATE public.prescriptions
            SET prescription_status = :status
            WHERE prescription_id = :id
        """), {
            "status": target_status,
            "id": prescription_id
        })

        log_prescription_action(
            conn,
            user_id,
            prescription_id,
            "prescription_" + target_status
        )

        return {
            "success": True,
            "prescription_id": prescription_id,
            "status": target_status
        }
