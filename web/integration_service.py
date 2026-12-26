
import csv
import hashlib
import io
import math
import re
import unicodedata
import zipfile

from datetime import date, datetime

from sqlalchemy import text

from web.audit_service import record_action
from web.gs1_parser import validate_gtin
from web.package_inventory import tracked_count


MAX_BYTES = 1024 * 1024
MAX_ROWS = 300


class IntegrationError(Exception):

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require_admin(conn, user_id):

    database = conn.execute(
        text("SELECT current_database()")
    ).scalar_one()

    if database != "pharmacy_test":
        raise IntegrationError("Entegrasyon modulu test asamasinda.", 503)

    allowed = conn.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM public.users
            WHERE user_id = :id
              AND role = 'admin'
              AND is_active = TRUE
        )
    """), {"id": user_id}).scalar_one()

    if not allowed:
        raise IntegrationError("Yonetici yetkisi gerekli.", 403)


def serialize(row):

    return {
        key: value.isoformat()
        if isinstance(value, (date, datetime))
        else value
        for key, value in dict(row).items()
    }


def normalize_header(value):

    value = str(value or "").casefold().replace("\u0131", "i")

    value = unicodedata.normalize("NFKD", value)

    return re.sub(r"[^a-z0-9]", "", value)


def read_file(filename, content):

    if not content or len(content) > MAX_BYTES:
        raise IntegrationError("Dosya en fazla 1 MB olabilir.")

    filename = filename.replace("\\", "/").split("/")[-1]

    if filename.lower().endswith(".csv"):

        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                decoded = content.decode("cp1254")
            except UnicodeDecodeError:
                raise IntegrationError("CSV karakter kodlamasi gecersiz.")

        try:
            dialect = csv.Sniffer().sniff(
                decoded[:4096], delimiters=",;\t"
            )
            rows = list(csv.reader(
                io.StringIO(decoded), dialect, strict=True
            ))
        except csv.Error:
            raise IntegrationError("CSV dosyasi okunamadi.")

    elif filename.lower().endswith(".xlsx"):

        try:
            from openpyxl import load_workbook

            with zipfile.ZipFile(io.BytesIO(content)) as archive:

                if (
                    len(archive.infolist()) > 200 or
                    sum(i.file_size for i in archive.infolist()) > 8 * MAX_BYTES
                ):
                    raise IntegrationError("Excel dosyasi cok buyuk.")

            book = load_workbook(
                io.BytesIO(content),
                read_only=True,
                data_only=False
            )

            try:
                sheet = book.active

                if (
                    (sheet.max_row or 0) > MAX_ROWS + 1
                    or (sheet.max_column or 0) > 50
                ):
                    raise IntegrationError("Excel satir veya sutun siniri asildi.")

                rows = list(sheet.iter_rows(
                    max_row=MAX_ROWS + 1,
                    max_col=sheet.max_column or 50,
                    values_only=True
                ))
            finally:
                book.close()

        except IntegrationError:
            raise
        except Exception:
            raise IntegrationError("Excel dosyasi okunamadi.")

    else:
        raise IntegrationError("Yalnizca CSV ve XLSX desteklenir.")

    if not rows or len(rows) < 2:
        raise IntegrationError("Dosyada veri bulunamadi.")

    if len(rows) > MAX_ROWS + 1:
        raise IntegrationError("En fazla 300 urun aktarilabilir.")

    headers = [normalize_header(v) for v in rows[0]]

    barcode_columns = [
        i for i, h in enumerate(headers)
        if h in {"barcode", "barkod", "gtin", "urunbarkodu"}
    ]

    stock_columns = [
        i for i, h in enumerate(headers)
        if h in {
            "stock", "stockquantity", "stok",
            "stokmiktari", "mevcutstok", "adet"
        }
    ]

    if len(barcode_columns) != 1 or len(stock_columns) != 1:
        raise IntegrationError(
            "Dosyada tek bir barkod ve stok sutunu bulunmalidir."
        )

    barcode_col = barcode_columns[0]
    stock_col = stock_columns[0]

    result = []

    for number, row in enumerate(rows[1:], start=2):

        if not any(v is not None and str(v).strip() for v in row):
            continue

        barcode = row[barcode_col] if len(row) > barcode_col else None
        stock = row[stock_col] if len(row) > stock_col else None

        if type(barcode) is float and math.isfinite(barcode) and barcode.is_integer():
            barcode = int(barcode)

        barcode = str(barcode if barcode is not None else "").strip()

        error = None
        target = None

        if (
            not barcode or len(barcode) > 32
            or barcode.startswith(("=", "+", "-", "@"))
            or any(ord(c) < 32 for c in barcode)
        ):
            error = "Gecersiz barkod."

        elif type(stock) is float and math.isfinite(stock) and stock.is_integer():
            target = int(stock)

        elif re.fullmatch(r"[0-9]+", str(stock or "").strip()):
            target = int(str(stock).strip())

        elif type(stock) is int:
            target = stock

        else:
            error = "Stok tam sayi olmalidir."

        if target is not None and not 0 <= target <= 2147483647:
            error = "Stok miktari gecersiz."
            target = None

        result.append({
            "row_number": number,
            "barcode": barcode[:64],
            "target_stock": target,
            "error": error
        })

    if not result:
        raise IntegrationError("Aktarilacak veri bulunamadi.")

    return result


def match_product(conn, barcode):

    normalized = barcode.zfill(14)

    if (
        barcode.isascii() and barcode.isdigit()
        and len(barcode) in (8, 12, 13, 14)
        and validate_gtin(normalized)
    ):

        rows = conn.execute(text("""
            SELECT product_id, name, barcode, stock_quantity
            FROM public.products
            WHERE is_active = TRUE
              AND (
                  barcode = :barcode
                  OR (
                    barcode ~ '^[0-9]{8,14}$'
                    AND lpad(barcode, 14, '0') = :gtin
                  )
              )
        """), {
            "barcode": barcode,
            "gtin": normalized
        }).mappings().all()

    else:

        rows = conn.execute(text("""
            SELECT product_id, name, barcode, stock_quantity
            FROM public.products
            WHERE is_active = TRUE AND barcode = :barcode
        """), {"barcode": barcode}).mappings().all()

    if len(rows) > 1:
        raise IntegrationError("Birden fazla urun eslesti.")

    return rows[0] if rows else None


def detail(conn, run_id, user_id):

    require_admin(conn, user_id)

    run = conn.execute(text("""
        SELECT * FROM public.integration_runs
        WHERE run_id = :id
    """), {"id": run_id}).mappings().one_or_none()

    if not run:
        raise IntegrationError("Entegrasyon kaydi bulunamadi.", 404)

    items = conn.execute(text("""
        SELECT i.*, p.name AS product_name
        FROM public.integration_run_items i
        LEFT JOIN public.products p ON p.product_id = i.product_id
        WHERE i.run_id = :id
        ORDER BY i.row_number
    """), {"id": run_id}).mappings().all()

    return {
        "success": True,
        "run": serialize(run),
        "items": [serialize(item) for item in items]
    }


def preview_import(conn, filename, source, content, user_id):

    require_admin(conn, user_id)

    if not isinstance(source, str) or not 1 <= len(source.strip()) <= 80:
        raise IntegrationError("Kaynak adi 1-80 karakter olmalidir.")

    records = read_file(filename, content)

    seen = set()
    items = []

    for row in records:

        error = row["error"]
        product = None

        if not error:

            try:
                product = match_product(conn, row["barcode"])
            except IntegrationError as exc:
                error = str(exc)

            if not error and product is None:
                error = "Eslesen aktif urun bulunamadi."

        if product is not None:

            pid = product["product_id"]

            if pid in seen:
                error = "Ayni urun dosyada tekrar ediyor."

            seen.add(pid)

            if (
                not error
                and row["target_stock"] < tracked_count(conn, pid)
            ):
                error = "Stok, kayitli fiziksel kutu sayisindan az olamaz."

        items.append({
            "row_number": row["row_number"],
            "input_barcode": row["barcode"],
            "product_id": product["product_id"] if product else None,
            "matched_barcode": product["barcode"] if product else None,
            "previous_stock": product["stock_quantity"] if product else None,
            "target_stock": row["target_stock"],
            "error_message": error
        })

    invalid = sum(bool(i["error_message"]) for i in items)

    run_id = conn.execute(text("""
        INSERT INTO public.integration_runs (
            source_name, file_name, file_hash, status,
            rows_total, rows_valid, rows_invalid, created_by
        )
        VALUES (
            :source, :filename, :hash, :status,
            :total, :valid, :invalid, :user_id
        )
        RETURNING run_id
    """), {
        "source": source.strip(),
        "filename": filename.replace("\\", "/").split("/")[-1][:255],
        "hash": hashlib.sha256(content).hexdigest(),
        "status": "invalid" if invalid else "previewed",
        "total": len(items),
        "valid": len(items) - invalid,
        "invalid": invalid,
        "user_id": user_id
    }).scalar_one()

    for item in items:
        item["run_id"] = run_id

    conn.execute(text("""
        INSERT INTO public.integration_run_items (
            run_id, row_number, input_barcode,
            product_id, matched_barcode,
            previous_stock, target_stock, error_message
        )
        VALUES (
            :run_id, :row_number, :input_barcode,
            :product_id, :matched_barcode,
            :previous_stock, :target_stock, :error_message
        )
    """), items)

    return detail(conn, run_id, user_id)


def apply_import(conn, run_id, user_id):

    require_admin(conn, user_id)

    conn.execute(text("SET LOCAL lock_timeout = '5s'"))

    run = conn.execute(text("""
        SELECT * FROM public.integration_runs
        WHERE run_id = :id
        FOR UPDATE
    """), {"id": run_id}).mappings().one_or_none()

    if not run or run["status"] != "previewed":
        raise IntegrationError("Bu aktarim uygulanamaz.", 409)

    if run["created_by"] != user_id:
        raise IntegrationError("Aktarimi olusturan yonetici onaylamalidir.", 403)

    if run["rows_invalid"]:
        raise IntegrationError("Hatali satirlar bulunan dosya uygulanamaz.", 409)

    conn.execute(text("""
        LOCK TABLE public.stock_movements
        IN SHARE ROW EXCLUSIVE MODE
    """))

    items = conn.execute(text("""
        SELECT * FROM public.integration_run_items
        WHERE run_id = :id
        ORDER BY product_id
    """), {"id": run_id}).mappings().all()

    if not items or len(items) != run["rows_total"]:
        raise IntegrationError("Aktarim kaydi eksik.", 409)

    seen = set()

    for item in items:

        pid = item["product_id"]

        if (
            pid is None or pid in seen
            or item["error_message"]
            or item["target_stock"] is None
        ):
            raise IntegrationError("Aktarim veri butunlugu hatasi.", 409)

        seen.add(pid)

        product = conn.execute(text("""
            SELECT barcode, stock_quantity, is_active
            FROM public.products
            WHERE product_id = :id
            FOR UPDATE
        """), {"id": pid}).mappings().one_or_none()

        if (
            not product or not product["is_active"]
            or product["barcode"] != item["matched_barcode"]
            or product["stock_quantity"] != item["previous_stock"]
        ):
            raise IntegrationError(
                "Stok degismis. Dosyayi yeniden onizleyin.", 409
            )

        if item["target_stock"] < tracked_count(conn, pid):
            raise IntegrationError("Kayitli kutular nedeniyle stok azaltilamaz.", 409)

    changed = 0

    for item in items:

        difference = item["target_stock"] - item["previous_stock"]

        if difference == 0:
            continue

        conn.execute(text("""
            UPDATE public.products
            SET stock_quantity = :stock
            WHERE product_id = :id
        """), {
            "stock": item["target_stock"],
            "id": item["product_id"]
        })

        conn.execute(text("""
            INSERT INTO public.stock_movements (
                product_id, movement_type, quantity,
                user_id, description
            )
            VALUES (
                :id, 'count_adjustment', :quantity,
                :user_id, :description
            )
        """), {
            "id": item["product_id"],
            "quantity": difference,
            "user_id": user_id,
            "description": "External stock integration #" + str(run_id)
        })

        changed += 1

    conn.execute(text("""
        UPDATE public.integration_runs
        SET status = 'applied',
            changed_count = :changed,
            applied_by = :user_id,
            applied_at = CURRENT_TIMESTAMP
        WHERE run_id = :id
    """), {
        "changed": changed,
        "user_id": user_id,
        "id": run_id
    })

    record_action(
        conn, user_id, "integration_applied",
        "Stock integration #" + str(run_id)
    )

    return detail(conn, run_id, user_id)


def history(conn, user_id):

    require_admin(conn, user_id)

    rows = conn.execute(text("""
        SELECT * FROM public.integration_runs
        ORDER BY run_id DESC
        LIMIT 100
    """)).mappings().all()

    return {
        "success": True,
        "runs": [serialize(row) for row in rows]
    }


def export_data(conn, user_id, format):

    require_admin(conn, user_id)

    rows = conn.execute(text("""
        SELECT barcode, name, category, stock_quantity,
               min_stock_level, price, expiry_date
        FROM public.products
        WHERE is_active = TRUE
        ORDER BY name
    """)).all()

    headers = [
        "barcode", "name", "category", "stock_quantity",
        "min_stock_level", "price", "expiry_date"
    ]

    if format == "csv":

        output = io.StringIO()

        writer = csv.writer(output, quoting=csv.QUOTE_ALL)

        writer.writerow(headers)

        for row in rows:

            values = []

            for value in row:

                if isinstance(value, str) and value.startswith(
                    ("=", "+", "-", "@", "\t", "\r")
                ):
                    value = "'" + value

                values.append(value)

            writer.writerow(values)

        return (
            io.BytesIO(output.getvalue().encode("utf-8-sig")),
            "stock_export.csv",
            "text/csv"
        )

    if format == "xlsx":

        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        book = Workbook()
        sheet = book.active
        sheet.title = "Urunler"

        sheet.append(headers)

        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="286044")

        for row in rows:

            sheet.append(list(row))

            for cell in sheet[sheet.max_row]:

                if isinstance(cell.value, str):
                    cell.data_type = "s"

            sheet.cell(sheet.max_row, 1).number_format = "@"

        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

        for column, width in zip("ABCDEFG", [20, 38, 23, 20, 20, 15, 18]):
            sheet.column_dimensions[column].width = width

        output = io.BytesIO()
        book.save(output)
        output.seek(0)

        return (
            output,
            "stock_export.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    raise IntegrationError("Gecersiz dosya formati.")
