from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import text

from web.postgres_db import get_connection
from web.audit_service import record_action


def validate_product(data):
    if not isinstance(data, dict):
        raise ValueError("Gecersiz urun verisi.")

    barcode = str(data.get("barcode") or "").strip()
    name = str(data.get("name") or "").strip()
    category = str(data.get("category") or "").strip()

    if not barcode or len(barcode) > 32:
        raise ValueError("Barkod 1-32 karakter olmalidir.")

    if not name or len(name) > 200:
        raise ValueError("Urun adi 1-200 karakter olmalidir.")

    if not category or len(category) > 80:
        raise ValueError("Kategori 1-80 karakter olmalidir.")

    def parse_integer(value, field):
        if isinstance(value, bool):
            raise ValueError(f"{field} tam sayi olmalidir.")

        try:
            number = int(str(value))
        except (TypeError, ValueError):
            raise ValueError(f"{field} tam sayi olmalidir.")

        if not 0 <= number <= 2147483647:
            raise ValueError(f"{field} gecersiz.")

        return number

    stock = parse_integer(data.get("stock"), "Stok")

    min_stock = parse_integer(
        data.get("min_stock_level"),
        "Minimum stok"
    )

    try:
        price = Decimal(str(data.get("price")))

        if (
            not price.is_finite()
            or price < 0
            or price > Decimal("9999999999.99")
            or price != price.quantize(Decimal("0.01"))
        ):
            raise ValueError("Gecersiz fiyat.")

    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Fiyat gecersiz veya hassasiyeti hatali.")

    expiry = data.get("expiry_date")
    expiry_date = None

    if expiry not in (None, ""):
        try:
            expiry_date = date.fromisoformat(str(expiry))

            if (
                expiry_date.isoformat() != expiry
                or not 2000 <= expiry_date.year <= 2100
            ):
                raise ValueError()

        except (TypeError, ValueError):
            raise ValueError("SKT YYYY-MM-DD formatinda olmalidir.")

    supplier_id = data.get("supplier_id")

    if supplier_id in (None, ""):
        supplier_id = None
    else:
        supplier_id = parse_integer(
            supplier_id, "Tedarikci ID"
        )

        if supplier_id == 0:
            raise ValueError("Gecersiz tedarikci.")

    return {
        "barcode": barcode,
        "name": name,
        "category": category,
        "stock": stock,
        "min_stock_level": min_stock,
        "price": price,
        "expiry_date": expiry_date,
        "supplier_id": supplier_id
    }


def create_product(data, user_id=None):
    product = validate_product(data)

    with get_connection() as conn:

        product_id = conn.execute(text("""
            INSERT INTO public.products (
                barcode,
                name,
                category,
                stock_quantity,
                min_stock_level,
                price,
                expiry_date,
                supplier_id
            )
            VALUES (
                :barcode,
                :name,
                :category,
                :stock,
                :min_stock_level,
                :price,
                :expiry_date,
                :supplier_id
            )
            RETURNING product_id
        """), product).scalar_one()

        if product["stock"] > 0:
            conn.execute(text("""
                INSERT INTO public.stock_movements (
                    product_id,
                    movement_type,
                    quantity,
                    user_id,
                    description
                )
                VALUES (
                    :product_id,
                    'stock_in',
                    :quantity,
                    :user_id,
                    :description
                )
            """), {
                "product_id": product_id,
                "quantity": product["stock"],
                "user_id": user_id,
                "description": "Initial product stock"
            })

        record_action(
            conn, user_id, "product_created",
            "Product #" + str(product_id)
        )

    return product_id



def update_product(product_id, data, user_id=None):

    if type(product_id) is not int or product_id <= 0:
        raise ValueError("Gecersiz urun ID.")

    if not isinstance(data, dict) or not data:
        raise ValueError("Guncellenecek urun verisi bulunamadi.")

    allowed_fields = {
        "barcode",
        "name",
        "category",
        "stock",
        "min_stock_level",
        "price",
        "expiry_date",
        "supplier_id"
    }

    if set(data) - allowed_fields:
        raise ValueError("Desteklenmeyen urun alani.")

    for field in ("barcode", "name", "category"):
        if field in data:
            if not isinstance(data[field], str):
                raise ValueError(f"{field} metin olmalidir.")

            if chr(0) in data[field]:
                raise ValueError(f"{field} gecersiz karakter iceriyor.")

    with get_connection() as conn:

        current = conn.execute(text("""
            SELECT
                product_id,
                barcode,
                name,
                category,
                stock_quantity AS stock,
                min_stock_level,
                price,
                expiry_date,
                supplier_id
            FROM public.products
            WHERE product_id = :product_id
              AND COALESCE(
                  (to_jsonb(products)->>'is_active')::boolean,
                  TRUE
              )
            FOR UPDATE
        """), {
            "product_id": product_id
        }).mappings().one_or_none()

        if current is None:
            return None

        merged = {
            "barcode": current["barcode"],
            "name": current["name"],
            "category": current["category"],
            "stock": current["stock"],
            "min_stock_level": current["min_stock_level"],
            "price": current["price"],
            "expiry_date": (
                current["expiry_date"].isoformat()
                if current["expiry_date"] is not None
                else None
            ),
            "supplier_id": current["supplier_id"]
        }

        merged.update(data)

        product = validate_product(merged)

        stock_difference = (
            product["stock"] - current["stock"]
        )

        parameters = {
            **product,
            "product_id": product_id
        }

        package_table = conn.execute(text("""
            SELECT to_regclass('public.product_packages')
        """)).scalar_one()

        if package_table is not None:

            from web.package_inventory import tracked_count

            if parameters["stock"] < tracked_count(conn, product_id):
                raise ValueError(
                    "Stok miktari takip edilen kutu sayisindan az olamaz."
                )

            if parameters["barcode"] != current["barcode"]:

                history_exists = conn.execute(text("""
                    SELECT EXISTS (
                        SELECT 1
                        FROM public.product_packages
                        WHERE product_id = :id
                    )
                """), {"id": product_id}).scalar_one()

                if history_exists:
                    raise ValueError(
                        "Kutu gecmisi bulunan urunun barkodu degistirilemez."
                    )

        updated_id = conn.execute(text("""
            UPDATE public.products
            SET
                barcode = :barcode,
                name = :name,
                category = :category,
                stock_quantity = :stock,
                min_stock_level = :min_stock_level,
                price = :price,
                expiry_date = :expiry_date,
                supplier_id = :supplier_id
            WHERE product_id = :product_id
            RETURNING product_id
        """), parameters).scalar_one()

        if stock_difference != 0:

            conn.execute(text("""
                INSERT INTO public.stock_movements (
                    product_id,
                    movement_type,
                    quantity,
                    user_id,
                    description
                )
                VALUES (
                    :product_id,
                    'count_adjustment',
                    :quantity,
                    :user_id,
                    :description
                )
            """), {
                "product_id": product_id,
                "quantity": stock_difference,
                "user_id": user_id,
                "description": "Product stock adjustment"
            })

        record_action(
            conn, user_id, "product_updated",
            "Product #" + str(updated_id)
        )

    return {
        "product_id": updated_id,
        "previous_stock": current["stock"],
        "current_stock": product["stock"],
        "stock_difference": stock_difference
    }

def delete_product(product_id, user_id=None):

    if type(product_id) is not int or product_id <= 0:
        raise ValueError("Gecersiz urun ID.")

    with get_connection() as conn:

        database = conn.execute(text(
            "SELECT current_database()"
        )).scalar_one()

        if database != "pharmacy_test":
            raise RuntimeError(
                "Urun silme islemi su anda yalnizca test DB icin acik."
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

        params = {"product_id": product_id}

        product = conn.execute(text("""
            SELECT
                product_id,
                name,
                stock_quantity,
                is_active
            FROM public.products
            WHERE product_id = :product_id
            FOR UPDATE
        """), params).mappings().one_or_none()

        if product is None:
            return {
                "success": False,
                "status": 404,
                "message": "Urun bulunamadi."
            }

        if not product["is_active"]:
            return {
                "success": False,
                "status": 409,
                "message": "Urun zaten pasif durumda."
            }

        if product["stock_quantity"] > 0:
            return {
                "success": False,
                "status": 409,
                "message": "Stokta bulunan urun silinemez."
            }

        pending = conn.execute(text("""
            SELECT EXISTS (
                SELECT 1
                FROM public.prescription_items pi
                JOIN public.prescriptions p
                    ON p.prescription_id = pi.prescription_id
                WHERE pi.product_id = :product_id
                  AND p.prescription_status = 'pending'
            )
        """), params).scalar_one()

        if pending:
            return {
                "success": False,
                "status": 409,
                "message": "Bekleyen recetede bulunan urun silinemez."
            }

        history = conn.execute(text("""
            SELECT
                EXISTS (
                    SELECT 1
                    FROM public.sale_items
                    WHERE product_id = :product_id
                ) AS has_sales,

                EXISTS (
                    SELECT 1
                    FROM public.prescription_items
                    WHERE product_id = :product_id
                ) AS has_prescriptions,

                EXISTS (
                    SELECT 1
                    FROM public.stock_movements
                    WHERE product_id = :product_id
                ) AS has_stock_movements
        """), params).mappings().one()

        if any(history.values()):

            deleted_id = conn.execute(text("""
                UPDATE public.products
                SET
                    is_active = FALSE,
                    deleted_at = CURRENT_TIMESTAMP
                WHERE product_id = :product_id
                RETURNING product_id
            """), params).scalar_one()

            record_action(
                conn, user_id, "product_deactivated",
                "Product #" + str(deleted_id)
            )

            return {
                "success": True,
                "status": 200,
                "product_id": deleted_id,
                "delete_type": "soft",
                "message": "Urun pasif hale getirildi."
            }

        deleted_id = conn.execute(text("""
            DELETE FROM public.products
            WHERE product_id = :product_id
            RETURNING product_id
        """), params).scalar_one()

        record_action(
            conn, user_id, "product_deleted",
            "Product #" + str(deleted_id)
        )

        return {
            "success": True,
            "status": 200,
            "product_id": deleted_id,
            "delete_type": "hard",
            "message": "Urun basariyla silindi."
        }
