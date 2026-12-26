
from sqlalchemy import text


class InventoryError(Exception):
    pass


def tracked_count(conn, product_id):
    return conn.execute(text("""
        SELECT COUNT(*)
        FROM public.product_packages
        WHERE product_id = :id
          AND status IN ('in_stock', 'reserved', 'quarantined')
    """), {"id": product_id}).scalar_one()


def plan_package_sale(conn, product, quantity, package_ids, customer_id):

    if not isinstance(package_ids, list):
        raise InventoryError("Gecersiz kutu listesi.")

    if any(
        type(pid) is not int or not 0 < pid <= 9223372036854775807
        for pid in package_ids
    ):
        raise InventoryError("Gecersiz kutu ID.")

    if len(package_ids) != len(set(package_ids)):
        raise InventoryError("Ayni kutu birden fazla satilamaz.")

    if len(package_ids) > quantity:
        raise InventoryError("Kutu sayisi satis adedini asiyor.")

    product_id = product["product_id"]
    tracked = tracked_count(conn, product_id)
    stock = product["stock_quantity"]

    if tracked > stock:
        raise InventoryError("Kutu ve toplam stok uyusmuyor.")

    untracked = stock - tracked

    if quantity - len(package_ids) > untracked:
        raise InventoryError(
            "Takip edilen kutular icin karekod okutulmalidir."
        )

    today = conn.execute(text("SELECT CURRENT_DATE")).scalar_one()

    selected = []

    for package_id in sorted(package_ids):

        package = conn.execute(text("""
            SELECT package_id, product_id, status, expiry_date
            FROM public.product_packages
            WHERE package_id = :id
            FOR UPDATE
        """), {"id": package_id}).mappings().one_or_none()

        if not package or package["product_id"] != product_id:
            raise InventoryError("Kutu bu urune ait degil.")

        if package["status"] not in ("in_stock", "reserved"):
            raise InventoryError("Bu kutu satisa uygun degil.")

        if package["expiry_date"] < today:
            raise InventoryError("Kutunun son kullanma tarihi gecmis.")

        reservation = conn.execute(text("""
            SELECT reservation_id, customer_id
            FROM public.package_reservations
            WHERE package_id = :id
              AND status = 'active'
            FOR UPDATE
        """), {"id": package_id}).mappings().one_or_none()

        if package["status"] == "reserved":

            if not reservation or reservation["customer_id"] != customer_id:
                raise InventoryError("Bu kutu baska bir musteriye ayrilmistir.")

        elif reservation:
            raise InventoryError("Kutu rezervasyon durumu uyusmuyor.")

        selected.append({
            "package_id": package_id,
            "status": package["status"],
            "reservation_id": (
                reservation["reservation_id"] if reservation else None
            )
        })

    return selected


def record_package_sale(conn, packages, sale_item_id, user_id):

    for package in packages:

        conn.execute(text("""
            UPDATE public.product_packages
            SET status = 'sold',
                updated_at = CURRENT_TIMESTAMP
            WHERE package_id = :id
        """), {"id": package["package_id"]})

        if package["reservation_id"] is not None:

            conn.execute(text("""
                UPDATE public.package_reservations
                SET status = 'delivered',
                    closed_by = :user_id,
                    closed_at = CURRENT_TIMESTAMP
                WHERE reservation_id = :id
                  AND status = 'active'
            """), {
                "id": package["reservation_id"],
                "user_id": user_id
            })

        conn.execute(text("""
            INSERT INTO public.product_package_events (
                package_id, event_type, from_status,
                to_status, user_id, sale_item_id
            )
            VALUES (
                :id, 'sell', :previous_status,
                'sold', :user_id, :sale_item_id
            )
        """), {
            "id": package["package_id"],
            "previous_status": package["status"],
            "user_id": user_id,
            "sale_item_id": sale_item_id
        })


def refund_tracked_packages(conn, sale_id, product_id, user_id):

    packages = conn.execute(text("""
        SELECT pp.package_id, pp.status, e.sale_item_id
        FROM public.product_package_events e
        JOIN public.sale_items si
            ON si.sale_item_id = e.sale_item_id
        JOIN public.product_packages pp
            ON pp.package_id = e.package_id
        WHERE si.sale_id = :sale_id
          AND si.product_id = :product_id
          AND e.event_type = 'sell'
        ORDER BY pp.package_id
        FOR UPDATE OF pp
    """), {
        "sale_id": sale_id,
        "product_id": product_id
    }).mappings().all()

    for package in packages:

        if package["status"] != "sold":
            raise InventoryError("Iade edilecek kutunun durumu uyumsuz.")

        conn.execute(text("""
            UPDATE public.product_packages
            SET status = 'quarantined',
                updated_at = CURRENT_TIMESTAMP
            WHERE package_id = :id
        """), {"id": package["package_id"]})

        conn.execute(text("""
            INSERT INTO public.product_package_events (
                package_id, event_type, from_status,
                to_status, user_id, sale_item_id, note
            )
            VALUES (
                :id, 'sale_refund', 'sold',
                'quarantined', :user_id, :sale_item_id,
                'Iade sonrasi fiziksel kontrol gerekli.'
            )
        """), {
            "id": package["package_id"],
            "user_id": user_id,
            "sale_item_id": package["sale_item_id"]
        })
