
from datetime import date
from decimal import Decimal
from sqlalchemy import text
from web.postgres_db import get_connection
from web.audit_service import record_action
from web.package_inventory import (
    InventoryError,
    plan_package_sale,
    record_package_sale,
    refund_tracked_packages
)


class SaleError(Exception):

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def positive_integer(value, field):

    if type(value) is not int or not 0 < value <= 2147483647:
        raise SaleError("Invalid " + field)

    return value


def require_test_database(conn):

    database = conn.execute(
        text("SELECT current_database()")
    ).scalar_one()

    if database != "pharmacy_test":
        raise SaleError("Sales writes are restricted to test DB.", 503)

    conn.execute(text("SET LOCAL lock_timeout = '5s'"))

    # Same child-table locking order as product deletion.
    conn.execute(text("""
        LOCK TABLE
            public.prescriptions,
            public.prescription_items,
            public.sale_items,
            public.stock_movements
        IN SHARE ROW EXCLUSIVE MODE
    """))


def create_sale(data, user_id):

    if not isinstance(data, dict):
        raise SaleError("Gecersiz JSON verisi.")

    product_id = positive_integer(
        data.get("product_id"), "product_id"
    )

    quantity = positive_integer(
        data.get("quantity"), "quantity"
    )

    user_id = positive_integer(user_id, "user_id")

    customer_id = data.get("customer_id")
    payment_method = data.get("payment_method")

    if customer_id is not None:
        positive_integer(customer_id, "customer_id")

    if payment_method not in ("cash", "credit_card", "other"):
        raise SaleError("Gecerli odeme yontemi seciniz.")

    with get_connection() as conn:

        require_test_database(conn)

        user = conn.execute(text("""
            SELECT user_id
            FROM public.users
            WHERE user_id = :id
        """), {"id": user_id}).scalar_one_or_none()

        if user is None:
            raise SaleError("Kullanici bulunamadi.", 404)

        if customer_id is not None:

            customer = conn.execute(text("""
                SELECT customer_id
                FROM public.customers
                WHERE customer_id = :id
            """), {"id": customer_id}).scalar_one_or_none()

            if customer is None:
                raise SaleError("Musteri bulunamadi.", 404)

        product = conn.execute(text("""
            SELECT product_id, stock_quantity, price,
                   expiry_date, category, is_active
            FROM public.products
            WHERE product_id = :id
            FOR UPDATE
        """), {"id": product_id}).mappings().one_or_none()

        if product is None:
            raise SaleError("Urun bulunamadi.", 404)

        if not product["is_active"]:
            raise SaleError("Pasif urun satilamaz.", 409)

        if product["category"] == "Re\u00e7eteli \u0130la\u00e7":
            raise SaleError("Receteli urun recete modulunden islenmelidir.")

        if product["stock_quantity"] < quantity:
            raise SaleError("Yetersiz stok.")

        try:
            selected_packages = plan_package_sale(
                conn,
                product,
                quantity,
                data.get("package_ids", []),
                customer_id
            )
        except InventoryError as exc:
            raise SaleError(str(exc), 409) from exc

        if quantity > len(selected_packages):
            expiry = product["expiry_date"]

            if expiry is None:

                if product["category"] != "Medikal Malzeme":
                    raise SaleError("Urunun SKT bilgisi eksik.")

            elif expiry < date.today():
                raise SaleError("Son kullanma tarihi gecmis urun satilamaz.")

        unit_price = product["price"]
        total = unit_price * quantity

        if total > Decimal("9999999999.99"):
            raise SaleError("Satis tutari izin verilen siniri asiyor.")

        sale_id = conn.execute(text("""
            INSERT INTO public.sales (
                total_amount, status, user_id, customer_id
            )
            VALUES (
                :total, 'completed', :user_id, :customer_id
            )
            RETURNING sale_id
        """), {
            "total": total,
            "user_id": user_id,
            "customer_id": customer_id
        }).scalar_one()

        sale_item_id = conn.execute(text("""
            INSERT INTO public.sale_items (
                sale_id, product_id, quantity,
                unit_price, line_total
            )
            VALUES (
                :sale_id, :product_id, :quantity,
                :unit_price, :total
            )
            RETURNING sale_item_id
        """), {
            "sale_id": sale_id,
            "product_id": product_id,
            "quantity": quantity,
            "unit_price": unit_price,
            "total": total
        }).scalar_one()

        conn.execute(text("""
            INSERT INTO public.payments (
                sale_id, payment_method
            )
            VALUES (:sale_id, :method)
        """), {
            "sale_id": sale_id,
            "method": payment_method
        })

        remaining = conn.execute(text("""
            UPDATE public.products
            SET stock_quantity = stock_quantity - :quantity
            WHERE product_id = :product_id
            RETURNING stock_quantity
        """), {
            "product_id": product_id,
            "quantity": quantity
        }).scalar_one()

        conn.execute(text("""
            INSERT INTO public.stock_movements (
                product_id, movement_type, quantity,
                user_id, description
            )
            VALUES (
                :product_id, 'sale', :quantity,
                :user_id, :description
            )
        """), {
            "product_id": product_id,
            "quantity": -quantity,
            "user_id": user_id,
            "description": "Sale #" + str(sale_id)
        })

        record_package_sale(
            conn, selected_packages, sale_item_id, user_id
        )

        record_action(
            conn, user_id, "sale_created",
            "Sale #" + str(sale_id)
        )

    return {
        "success": True,
        "message": "Satis basariyla kaydedildi.",
        "sale_id": sale_id,
        "customer_id": customer_id,
        "remaining_stock": remaining,
        "tracked_packages_sold": len(selected_packages),
        "total_price": float(total),
        "payment_method": payment_method
    }


def refund_sale(sale_id, user_id):

    positive_integer(sale_id, "sale_id")
    positive_integer(user_id, "user_id")

    with get_connection() as conn:

        require_test_database(conn)

        sale = conn.execute(text("""
            SELECT sale_id, status
            FROM public.sales
            WHERE sale_id = :id
            FOR UPDATE
        """), {"id": sale_id}).mappings().one_or_none()

        if sale is None:
            raise SaleError("Satis bulunamadi.", 404)

        if sale["status"] != "completed":
            raise SaleError("Bu satis iade edilemez.", 409)

        items = conn.execute(text("""
            SELECT product_id, SUM(quantity) AS quantity
            FROM public.sale_items
            WHERE sale_id = :id
            GROUP BY product_id
            ORDER BY product_id
        """), {"id": sale_id}).mappings().all()

        if not items:
            raise SaleError("Satis kalemi bulunamadi.", 409)

        for item in items:

            product = conn.execute(text("""
                SELECT is_active, stock_quantity
                FROM public.products
                WHERE product_id = :id
                FOR UPDATE
            """), {
                "id": item["product_id"]
            }).mappings().one_or_none()

            if product is None or not product["is_active"]:
                raise SaleError(
                    "Pasif veya eksik urun nedeniyle iade yapilamadi.",
                    409
                )

            if product["stock_quantity"] + item["quantity"] > 2147483647:
                raise SaleError("Stok siniri asiliyor.", 409)

        for item in items:

            conn.execute(text("""
                UPDATE public.products
                SET stock_quantity = stock_quantity + :quantity
                WHERE product_id = :product_id
            """), dict(item))

            conn.execute(text("""
                INSERT INTO public.stock_movements (
                    product_id, movement_type, quantity,
                    user_id, description
                )
                VALUES (
                    :product_id, 'return', :quantity,
                    :user_id, :description
                )
            """), {
                "product_id": item["product_id"],
                "quantity": item["quantity"],
                "user_id": user_id,
                "description": "Refund #" + str(sale_id)
            })

            try:
                refund_tracked_packages(
                    conn, sale_id, item["product_id"], user_id
                )
            except InventoryError as exc:
                raise SaleError(str(exc), 409) from exc

        conn.execute(text("""
            UPDATE public.sales
            SET status = 'refunded'
            WHERE sale_id = :id
        """), {"id": sale_id})

        record_action(
            conn, user_id, "sale_refunded",
            "Sale #" + str(sale_id)
        )

    return {
        "success": True,
        "sale_id": sale_id,
        "message": "Satis iade edildi. Stoklar guncellendi."
    }
