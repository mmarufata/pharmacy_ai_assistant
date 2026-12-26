from web import postgres_db
from flask import Flask, render_template, request, jsonify


app = Flask(__name__)

from web.auth_routes import register_auth_routes
register_auth_routes(app)
from flask import g
from web.access_control import register_access_control
register_access_control(app)
from flask import session, redirect, url_for, make_response
from web.auth_service import get_authenticated_user



import re

@app.route("/")
def home():

    user = get_authenticated_user(session.get("user_id"))

    if user is None:
        session.clear()
        return redirect(url_for("login_page"))

    response = make_response(render_template("index.html"))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/login")
def login_page():

    user = get_authenticated_user(session.get("user_id"))

    if user is not None:
        return redirect(url_for("home"))

    response = make_response(render_template("login.html"))
    response.headers["Cache-Control"] = "no-store"
    return response



@app.post("/api/reports/ai/generate")
def generate_ai_report():

    from ai.app.reporting import generate_report

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Ge\u00e7ersiz istek."
        }), 400

    request_text = data.get("request_text")

    if not isinstance(request_text, str):
        request_text = ""

    request_text = request_text.strip()

    if not request_text or len(request_text) > 2000:
        return jsonify({
            "success": False,
            "message": "1-2000 karakter arasinda rapor istegi yazin."
        }), 400

    try:
        result = generate_report(
            request_text=request_text,
            user_id=g.current_user["user_id"]
        )

        if result.get("status") in ("ok", "partial"):
            from web.ai_report_service import save_ai_report

            try:
                result["report_id"] = save_ai_report(
                    g.current_user["user_id"], result
                )
            except Exception:
                app.logger.exception("AI report archive failed")
                result["archive_warning"] = (
                    "Rapor olusturuldu ancak kaydedilemedi."
                )

        return jsonify(result)

    except Exception:
        app.logger.exception("AI report generation failed")

        return jsonify({
            "status": "error",
            "message": "AI raporu olusturulamadi."
        }), 500



@app.get("/api/reports/ai/history")
def get_ai_report_history():
    from web.ai_report_service import list_ai_reports

    return jsonify({
        "success": True,
        "reports": list_ai_reports(g.current_user["user_id"])
    })


@app.get("/api/reports/ai/<int:report_id>")
def get_ai_report_detail(report_id):
    from web.ai_report_service import get_ai_report

    try:
        return jsonify({
            "success": True,
            "report": get_ai_report(
                g.current_user["user_id"], report_id
            )
        })
    except LookupError:
        return jsonify({
            "success": False,
            "message": "Rapor bulunamadi."
        }), 404


@app.get("/api/reports/ai/<int:report_id>/download/<file_format>")
def download_ai_report(report_id, file_format):

    from io import BytesIO
    from flask import send_file
    from web.ai_report_service import (
        get_ai_report,
        export_ai_pdf,
        export_ai_excel
    )

    if file_format not in ("pdf", "xlsx"):
        return jsonify({
            "success": False,
            "message": "Gecersiz dosya formati."
        }), 400

    try:
        report = get_ai_report(
            g.current_user["user_id"], report_id
        )

        if file_format == "pdf":
            content = export_ai_pdf(report)
            mime = "application/pdf"
        else:
            content = export_ai_excel(report)
            mime = (
                "application/vnd.openxmlformats-"
                "officedocument.spreadsheetml.sheet"
            )

        return send_file(
            BytesIO(content),
            mimetype=mime,
            as_attachment=True,
            download_name=f"EczaneAI_Rapor_{report_id}.{file_format}",
            max_age=0
        )

    except LookupError:
        return jsonify({
            "success": False,
            "message": "Rapor bulunamadi."
        }), 404

    except Exception:
        app.logger.exception("AI report export failed")
        return jsonify({
            "success": False,
            "message": "Rapor indirilemedi."
        }), 500


@app.route("/api/query", methods=["POST"])
def query():

    from ai.app.assistant import answer_question

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Geçersiz istek."
        }), 400

    question = data.get("question")

    if not isinstance(question, str) or not question.strip():
        return jsonify({
            "success": False,
            "message": "Lütfen bir soru yaz."
        }), 400

    question = question.strip()

    if len(question) > 2000:
        return jsonify({
            "success": False,
            "message": "Soru en fazla 2000 karakter olabilir."
        }), 400

    try:

        model = data.get("model", "gemini")

        if not isinstance(model, str) or model not in (
            "gemini", "pharmacy_ai"
        ):
            return jsonify({
                "success": False,
                "status": "error",
                "code": "INVALID_MODEL",
                "message": "Geçersiz yapay zekâ modeli seçildi."
            }), 400

        result = answer_question(
            question=question,
            model=model,
            user_id=g.current_user["user_id"]
        )

        result["model"] = model

        result["success"] = result["status"] == "ok"

        response = jsonify(result)
        response.headers["Cache-Control"] = "no-store"

        return response, 200

    except Exception:

        app.logger.exception("AI query failed")

        return jsonify({
            "success": False,
            "status": "error",
            "message": "AI sorgusu sırasında bir hata oluştu."
        }), 500



# ==========================================
# MÜŞTERİ YÖNETİMİ - LİSTELEME
# ==========================================


# ==========================================
# POSTGRESQL CUSTOMER MANAGEMENT
# ==========================================

def validate_customer_payload(data, existing=None):
    if not isinstance(data, dict):
        raise ValueError("Gecersiz JSON verisi.")

    existing = existing or {}

    def field(key, default=""):
        value = data.get(key, existing.get(key, default))

        if value is None:
            return ""

        if not isinstance(value, str):
            raise ValueError(key + " metin olmalidir.")

        return value.strip()

    if "first_name" in data or "last_name" in data:
        first_name = field("first_name")
        last_name = field("last_name")

    elif "name" in data:
        name = field("name")

        if name == (
            existing.get("first_name", "") + " " +
            existing.get("last_name", "")
        ).strip():
            first_name = existing["first_name"]
            last_name = existing["last_name"]
        else:
            parts = name.rsplit(None, 1)

            if len(parts) != 2:
                raise ValueError("Ad ve soyad zorunludur.")

            first_name, last_name = parts
    else:
        first_name = field("first_name")
        last_name = field("last_name")

    if not first_name or not last_name:
        raise ValueError("Ad ve soyad zorunludur.")

    if len(first_name + " " + last_name) > 120:
        raise ValueError("Ad soyad en fazla 120 karakter olabilir.")

    phone = field("phone")
    email = field("email")
    notes = field("notes")
    insurance = field("insurance_status", "none")

    if phone and not re.fullmatch(r"05[0-9]{9}", phone):
        raise ValueError("Telefon 05 ile baslamali ve 11 rakam olmalidir.")

    if email and (
        len(email) > 254 or
        not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
    ):
        raise ValueError("Gecersiz e-posta adresi.")

    if len(notes) > 500:
        raise ValueError("Notlar en fazla 500 karakter olabilir.")

    if insurance not in ("sgk", "private", "none"):
        raise ValueError("Gecersiz sigorta durumu.")

    return {
        "first_name": first_name,
        "last_name": last_name,
        "phone": phone or None,
        "email": email or None,
        "notes": notes or None,
        "insurance_status": insurance
    }


def ensure_customer_test_database(conn):
    from sqlalchemy import text

    db = conn.execute(text(
        "SELECT current_database()"
    )).scalar_one()

    if db != "pharmacy_test":
        raise PermissionError("Musteri yazma islemi sadece test DB icin acik.")

    conn.execute(text("SET LOCAL lock_timeout = '5s'"))


@app.route("/api/customers", methods=["GET"])
def get_customers():
    from sqlalchemy import text
    from web.postgres_db import get_engine

    try:
        with get_engine().connect() as conn:
            rows = conn.execute(text("""
                SELECT
                    customer_id AS id,
                    customer_id,
                    first_name,
                    last_name,
                    CONCAT(first_name, ' ', last_name) AS name,
                    insurance_status,
                    COALESCE(phone, '') AS phone,
                    COALESCE(email, '') AS email,
                    COALESCE(notes, '') AS notes,
                    created_at
                FROM public.customers
                ORDER BY first_name, last_name, customer_id
            """)).mappings().all()

            customers = [dict(row) for row in rows]

        return jsonify({
            "success": True,
            "customers": customers
        }), 200

    except Exception:
        app.logger.exception("Customer list error")

        return jsonify({
            "success": False,
            "message": "Musteriler alinamadi."
        }), 500


@app.route("/api/customers", methods=["POST"])
def add_customer():
    from sqlalchemy import text
    from web.postgres_db import get_engine

    try:
        data = validate_customer_payload(
            request.get_json(silent=True)
        )

        with get_engine().begin() as conn:
            ensure_customer_test_database(conn)

            customer_id = conn.execute(text("""
                INSERT INTO public.customers (
                    first_name,
                    last_name,
                    phone,
                    email,
                    notes,
                    insurance_status
                )
                VALUES (
                    :first_name,
                    :last_name,
                    :phone,
                    :email,
                    :notes,
                    :insurance_status
                )
                RETURNING customer_id
            """), data).scalar_one()

            from web.audit_service import record_action

            record_action(
                conn, g.current_user["user_id"],
                "customer_created",
                "Customer #" + str(customer_id)
            )

        return jsonify({
            "success": True,
            "message": "Musteri basariyla eklendi.",
            "customer_id": customer_id
        }), 201

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except PermissionError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 403

    except Exception:
        app.logger.exception("Customer insert error")

        return jsonify({
            "success": False,
            "message": "Musteri eklenemedi."
        }), 500


@app.route("/api/customers/<int:customer_id>", methods=["PUT"])
def update_customer(customer_id):
    from sqlalchemy import text
    from web.postgres_db import get_engine

    try:
        with get_engine().begin() as conn:
            ensure_customer_test_database(conn)

            existing = conn.execute(text("""
                SELECT first_name, last_name,
                       phone, email, notes, insurance_status
                FROM public.customers
                WHERE customer_id = :id
                FOR UPDATE
            """), {"id": customer_id}).mappings().first()

            if existing is None:
                return jsonify({
                    "success": False,
                    "message": "Musteri bulunamadi."
                }), 404

            data = validate_customer_payload(
                request.get_json(silent=True),
                dict(existing)
            )

            data["customer_id"] = customer_id

            conn.execute(text("""
                UPDATE public.customers
                SET first_name = :first_name,
                    last_name = :last_name,
                    phone = :phone,
                    email = :email,
                    notes = :notes,
                    insurance_status = :insurance_status
                WHERE customer_id = :customer_id
            """), data)

            from web.audit_service import record_action

            record_action(
                conn, g.current_user["user_id"],
                "customer_updated",
                "Customer #" + str(customer_id)
            )

        return jsonify({
            "success": True,
            "message": "Musteri bilgileri guncellendi."
        }), 200

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except PermissionError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 403

    except Exception:
        app.logger.exception("Customer update error")

        return jsonify({
            "success": False,
            "message": "Musteri guncellenemedi."
        }), 500


@app.route("/api/customers/<int:customer_id>", methods=["DELETE"])
def delete_customer(customer_id):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    from web.postgres_db import get_engine

    try:
        with get_engine().begin() as conn:
            ensure_customer_test_database(conn)

            customer = conn.execute(text("""
                SELECT customer_id
                FROM public.customers
                WHERE customer_id = :id
                FOR UPDATE
            """), {"id": customer_id}).scalar_one_or_none()

            if customer is None:
                return jsonify({
                    "success": False,
                    "message": "Musteri bulunamadi."
                }), 404

            has_history = conn.execute(text("""
                SELECT
                    EXISTS (
                        SELECT 1 FROM public.sales
                        WHERE customer_id = :id
                    )
                    OR
                    EXISTS (
                        SELECT 1 FROM public.prescriptions
                        WHERE customer_id = :id
                    )
            """), {"id": customer_id}).scalar_one()

            if has_history:
                return jsonify({
                    "success": False,
                    "message": (
                        "Satis veya recete gecmisi bulunan "
                        "musteri silinemez."
                    )
                }), 409

            conn.execute(text("""
                DELETE FROM public.customers
                WHERE customer_id = :id
            """), {"id": customer_id})

            from web.audit_service import record_action

            record_action(
                conn, g.current_user["user_id"],
                "customer_deleted",
                "Customer #" + str(customer_id)
            )

        return jsonify({
            "success": True,
            "message": "Musteri basariyla silindi."
        }), 200

    except PermissionError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 403

    except IntegrityError:
        return jsonify({
            "success": False,
            "message": "Bagli kayitlari bulunan musteri silinemez."
        }), 409

    except Exception:
        app.logger.exception("Customer delete error")

        return jsonify({
            "success": False,
            "message": "Musteri silinemedi."
        }), 500




# ==========================================
# MÜŞTERİ YÖNETİMİ - EKLEME
# ==========================================


# ==========================================
# MÜŞTERİ YÖNETİMİ - SİLME API
# ==========================================


# ==========================================
# MÜŞTERİ YÖNETİMİ - GÜNCELLEME API
# ==========================================


# ==========================================
# ÜRÜN YÖNETİMİ - LİSTELEME API
# ==========================================

@app.route("/api/products", methods=["GET"])
def get_products():
    try:
        from datetime import date
        from sqlalchemy import text
        from web.postgres_db import get_connection as pg_connection

        today = date.today()

        with pg_connection() as connection:
            products = connection.execute(text("""
                SELECT
                    product_id AS id,
                    barcode,
                    name,
                    category,
                    stock_quantity AS stock,
                    min_stock_level,
                    price,
                    expiry_date,
                    supplier_id
                FROM public.products
                WHERE COALESCE(
                    (to_jsonb(products)->>'is_active')::boolean,
                    TRUE
                )
                ORDER BY product_id DESC
            """)).mappings().all()

        product_list = []

        for product in products:
            item = dict(product)
            expiry = item["expiry_date"]

            item["price"] = float(item["price"])
            item["expiry_date"] = (
                expiry.isoformat() if expiry else None
            )

            if expiry is None:
                days_left = None
                expiry_status = "unknown"
                expiry_label = "Tarih Belirtilmemis"
            else:
                days_left = (expiry - today).days

                if days_left < 0:
                    expiry_status = "expired"
                    expiry_label = "SKT Gecmis"
                elif days_left <= 30:
                    expiry_status = "warning"
                    expiry_label = "SKT Yaklasiyor"
                else:
                    expiry_status = "safe"
                    expiry_label = "SKT Uygun"

            item["days_left"] = days_left
            item["expiry_status"] = expiry_status
            item["expiry_label"] = expiry_label

            product_list.append(item)

        return jsonify({
            "success": True,
            "products": product_list
        }), 200

    except Exception:
        app.logger.exception("PostgreSQL urunleri listelenemedi")

        return jsonify({
            "success": False,
            "message": "Urunler listelenirken hata olustu."
        }), 500

# ==========================================
# AI - AKILLI STOK ANALİZİ API
# ==========================================

@app.route("/api/ai/stock-analysis", methods=["GET"])
def stock_analysis():
    from datetime import date

    try:
        from sqlalchemy import text
        from web.postgres_db import get_engine
        from web.settings_service import read_settings

        settings = read_settings()

        critical_limit = int(settings["criticalStockLimit"])
        expiry_warning_days = int(settings["expiryWarningDays"])

        with get_engine().connect() as connection:
            rows = connection.execute(text("""
                SELECT
                    p.product_id AS id,
                    p.name,
                    p.stock_quantity AS stock,
                    p.min_stock_level,
                    p.expiry_date,
                    COALESCE(
                        SUM(si.quantity) FILTER (
                            WHERE s.status = 'completed'
                            AND s.sale_date >=
                                CURRENT_TIMESTAMP - INTERVAL '30 days'
                        ), 0
                    ) AS sold_last_30_days
                FROM public.products p
                LEFT JOIN public.sale_items si
                    ON si.product_id = p.product_id
                LEFT JOIN public.sales s
                    ON s.sale_id = si.sale_id
                WHERE p.is_active = TRUE
                GROUP BY
                    p.product_id,
                    p.name,
                    p.stock_quantity,
                    p.min_stock_level,
                    p.expiry_date
                ORDER BY p.name
            """)).mappings().all()

        analyses = []

        for row in rows:
            product = dict(row)

            stock = int(product["stock"] or 0)
            product_min_stock = int(product["min_stock_level"])
            sold = int(product["sold_last_30_days"] or 0)
            daily_average = sold / 30

            # SKT KONTROLU
            expiry_date = product["expiry_date"]
            today = date.today()

            if expiry_date:
                expiry = (expiry_date if isinstance(expiry_date, date) else date.fromisoformat(expiry_date))
                days_until_expiry = (expiry - today).days
            else:
                days_until_expiry = None

            is_expired = (
                days_until_expiry is not None
                and days_until_expiry < 0
            )

            # RISK HESAPLAMASI
            if is_expired:
                estimated_days = 0
                risk = "SKT Geçmiş"

            elif (
                days_until_expiry is not None
                and days_until_expiry <= expiry_warning_days
            ):
                risk = "SKT Yaklaşıyor"
                estimated_days = (
                    round(stock / daily_average, 1)
                    if daily_average > 0 else None
                )

            elif stock <= 0:
                estimated_days = 0
                risk = "Kritik"

            elif stock <= product_min_stock:
                estimated_days = (
                    round(stock / daily_average, 1)
                    if daily_average > 0 else None
                )
                risk = "Kritik"

            elif daily_average == 0:
                estimated_days = None
                risk = "Veri Yetersiz"

            else:
                estimated_days = round(
                    stock / daily_average, 1
                )

                if estimated_days <= 3:
                    risk = "Kritik"
                elif estimated_days <= 7:
                    risk = "Yüksek"
                elif estimated_days <= 14:
                    risk = "Orta"
                else:
                    risk = "Düşük"

            # SIPARIS ONERISI
            if is_expired:
                recommendation = (
                    "Ürünün son kullanma tarihi geçmiş. "
                    "Satışa sunmayın, stoktan ayırın."
                )
                suggested_order = 0

            elif (
                days_until_expiry is not None
                and days_until_expiry <= expiry_warning_days
            ):
                recommendation = (
                    "Son kullanma tarihi yaklaşıyor. "
                    "Öncelikle mevcut stoğu değerlendirin."
                )
                suggested_order = 0

            elif stock <= 0:
                recommendation = (
                    "Stok tükendi. Acil sipariş oluşturun."
                )
                suggested_order = max(
                    0, round(daily_average * 30 - stock + 0.5)
                )

            
            elif daily_average == 0 and stock <= product_min_stock:
                recommendation = (
                    "Kritik stok seviyesi. "
                    "Satış geçmişi yetersiz; manuel sipariş kontrolü yapın."
                )
                suggested_order = 0

            elif daily_average == 0:
                recommendation = (
                    "Satış verisi yetersiz. "
                    "Stok durumunu manuel kontrol edin."
                )
                suggested_order = 0

            elif (
                stock <= product_min_stock
                or estimated_days <= 7
            ):
                suggested_order = max(
                    0, round(daily_average * 30 - stock + 0.5)
                )

                if suggested_order > 0:
                    recommendation = (
                        "Stok seviyesi kritik. Yeni sipariş planlayın."
                    )
                else:
                    recommendation = (
                        "Stok seviyesi kritik ancak mevcut stok "
                        "tahmini 30 günlük talebi karşılıyor. "
                        "Stok durumunu takip edin."
                    )

            elif estimated_days <= 14:
                recommendation = (
                    "Stok seviyesini takip edin. "
                    "Sipariş hazırlığı yapın."
                )
                suggested_order = max(
                    0, round(daily_average * 30 - stock + 0.5)
                )

            else:
                recommendation = "Stok seviyesi yeterli."
                suggested_order = 0

            analyses.append({
                "product_id": product["id"],
                "product_name": product["name"],
                "current_stock": stock,
                "min_stock_level": product_min_stock,
                "sold_last_30_days": sold,
                "daily_average_sales": round(daily_average, 2),
                "estimated_days_remaining": estimated_days,
                "days_until_expiry": days_until_expiry,
                "risk_level": risk,
                "recommendation": recommendation,
                "suggested_order_quantity": suggested_order
            })

        return jsonify({
            "success": True,
            "critical_stock_limit": critical_limit,
            "expiry_warning_days": expiry_warning_days,
            "analysis": analyses
        }), 200

    except Exception:
        app.logger.exception("Stok analizi yapılamadı")

        return jsonify({
            "success": False,
            "message": "Stok analizi sırasında hata oluştu."
        }), 500
# ==========================================
# ÜRÜN YÖNETİMİ - EKLEME API
# ==========================================

@app.route("/api/products", methods=["POST"])
def add_product():
    from sqlalchemy.exc import IntegrityError
    from web.product_service import create_product

    data = request.get_json(silent=True)

    try:
        product_id = create_product(data, user_id=g.current_user["user_id"])

        return jsonify({
            "success": True,
            "message": "?r?n ba?ar?yla kaydedildi.",
            "product_id": product_id
        }), 201

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except IntegrityError as error:
        code = getattr(error.orig, "sqlstate", None)

        if code == "23505":
            message = "Bu barkod zaten kay?tl?."
            status = 409

        elif code == "23503":
            message = "Se?ilen tedarik?i bulunamad?."
            status = 400

        elif code == "23514":
            message = "?r?n bilgileri veritaban? kurallar?na uygun de?il."
            status = 400

        else:
            message = "?r?n kayd? veri b?t?nl??? nedeniyle olu?turulamad?."
            status = 409

        return jsonify({
            "success": False,
            "message": message
        }), status

    except Exception:
        app.logger.exception("PostgreSQL ?r?n kay?t hatas?")

        return jsonify({
            "success": False,
            "message": "?r?n kaydedilirken bir hata olu?tu."
        }), 500

    # ==========================================
# URUN GUNCELLEME API
# ==========================================

@app.route("/api/products/<int:product_id>", methods=["PUT"])
def update_product(product_id):
    from sqlalchemy.exc import IntegrityError
    from web.product_service import update_product as pg_update_product

    data = request.get_json(silent=True)

    try:

        result = pg_update_product(product_id, data, user_id=g.current_user["user_id"])

        if result is None:
            return jsonify({
                "success": False,
                "message": "\u00dcr\u00fcn bulunamad\u0131."
            }), 404

        return jsonify({
            "success": True,
            "message": "\u00dcr\u00fcn ba\u015far\u0131yla g\u00fcncellendi.",
            **result
        }), 200

    except ValueError as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except IntegrityError as error:

        code = getattr(error.orig, "sqlstate", None)

        if code == "23505":
            message = "Bu barkod zaten kay\u0131tl\u0131."
            status = 409

        elif code == "23503":
            message = "Se\u00e7ilen tedarik\u00e7i bulunamad\u0131."
            status = 400

        elif code == "23514":
            message = (
                "\u00dcr\u00fcn bilgileri veritaban\u0131 "
                "kurallar\u0131na uygun de\u011fil."
            )
            status = 400

        else:
            message = (
                "Veri b\u00fct\u00fcnl\u00fc\u011f\u00fc "
                "nedeniyle g\u00fcncelleme yap\u0131lamad\u0131."
            )
            status = 409

        return jsonify({
            "success": False,
            "message": message
        }), status

    except Exception:

        app.logger.exception(
            "PostgreSQL product update error"
        )

        return jsonify({
            "success": False,
            "message": (
                "\u00dcr\u00fcn g\u00fcncellenirken "
                "bir hata olu\u015ftu."
            )
        }), 500

    # ==========================================
# URUN SILME API
# ==========================================

@app.route("/api/products/<int:product_id>", methods=["DELETE"])

def delete_product(product_id):
    from sqlalchemy.exc import DBAPIError, IntegrityError
    from web.product_service import delete_product as pg_delete_product

    try:
        result = pg_delete_product(product_id, user_id=g.current_user["user_id"])
        status = result.pop("status")
        return jsonify(result), status

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except IntegrityError:
        return jsonify({
            "success": False,
            "message": "Veri butunlugu nedeniyle urun silinemedi."
        }), 409

    except DBAPIError as error:
        code = (
            getattr(error.orig, "sqlstate", None)
            or getattr(error.orig, "pgcode", None)
        )

        if code in ("55P03", "40P01", "40001"):
            return jsonify({
                "success": False,
                "message": "Urun su anda islem goruyor. Tekrar deneyiniz."
            }), 409

        app.logger.exception("PostgreSQL product delete error")

        return jsonify({
            "success": False,
            "message": "Urun silinirken hata olustu."
        }), 500

    except Exception:
        app.logger.exception("PostgreSQL product delete error")

        return jsonify({
            "success": False,
            "message": "Urun silinirken hata olustu."
        }), 500


# ==========================================
# SATIŞ İADE API
# ==========================================

@app.route("/api/sales/<int:sale_id>/refund", methods=["POST"])
def refund_sale(sale_id):
    from sqlalchemy.exc import DBAPIError, IntegrityError
    from web.sales_service import (
        refund_sale as pg_refund_sale,
        SaleError
    )

    try:
        result = pg_refund_sale(sale_id, user_id=g.current_user["user_id"])

        return jsonify(result), 200

    except SaleError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), error.status

    except IntegrityError:
        return jsonify({
            "success": False,
            "message": "Iade veri butunlugu hatasi."
        }), 409

    except DBAPIError as error:
        code = (
            getattr(error.orig, "sqlstate", None)
            or getattr(error.orig, "pgcode", None)
        )

        if code in ("55P03", "40P01", "40001"):
            return jsonify({
                "success": False,
                "message": "Satis su anda islem goruyor."
            }), 409

        app.logger.exception("PostgreSQL refund error")

        return jsonify({
            "success": False,
            "message": "Iade islemi tamamlanamadi."
        }), 500

    except Exception:
        app.logger.exception("Refund error")

        return jsonify({
            "success": False,
            "message": "Iade sirasinda hata olustu."
        }), 500

    # ==========================================
# SATIS OLUSTURMA API
# ==========================================

@app.route("/api/sales", methods=["POST"])
def create_sale():
    from sqlalchemy.exc import DBAPIError, IntegrityError
    from web.sales_service import (
        create_sale as pg_create_sale,
        SaleError
    )

    try:
        data = request.get_json(silent=True)

        # Temporary test actor. Replace with authenticated user.
        result = pg_create_sale(data, user_id=g.current_user["user_id"])

        return jsonify(result), 201

    except SaleError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), error.status

    except IntegrityError:
        return jsonify({
            "success": False,
            "message": "Satis veri butunlugu hatasi."
        }), 409

    except DBAPIError as error:
        code = (
            getattr(error.orig, "sqlstate", None)
            or getattr(error.orig, "pgcode", None)
        )

        if code in ("55P03", "40P01", "40001"):
            return jsonify({
                "success": False,
                "message": "Urun su anda islem goruyor. Tekrar deneyiniz."
            }), 409

        app.logger.exception("PostgreSQL sale error")

        return jsonify({
            "success": False,
            "message": "Satis kaydedilemedi."
        }), 500

    except Exception:
        app.logger.exception("Sale creation error")

        return jsonify({
            "success": False,
            "message": "Satis sirasinda hata olustu."
        }), 500

    
# ==========================================
# SATIŞ GEÇMİŞİ API
# ==========================================

@app.route("/api/sales", methods=["GET"])
def get_sales():
    from sqlalchemy import text
    from web.postgres_db import get_connection as pg_connection

    try:
        with pg_connection() as conn:

            rows = conn.execute(text("""
                SELECT
                    s.sale_id AS id,
                    si.sale_item_id,
                    p.product_id,
                    p.name AS product_name,
                    p.barcode,
                    si.quantity,
                    si.unit_price,
                    si.line_total AS total_price,
                    s.sale_date,
                    s.status,
                    s.customer_id,
                    CASE
                        WHEN c.customer_id IS NULL THEN NULL
                        ELSE CONCAT(c.first_name, ' ', c.last_name)
                    END AS customer_name,
                    pay.payment_method
                FROM public.sales s
                JOIN public.sale_items si
                    ON si.sale_id = s.sale_id
                JOIN public.products p
                    ON p.product_id = si.product_id
                LEFT JOIN public.customers c
                    ON c.customer_id = s.customer_id
                LEFT JOIN public.payments pay
                    ON pay.sale_id = s.sale_id
                ORDER BY s.sale_id DESC, si.sale_item_id DESC
            """)).mappings().all()

            sales = []

            for row in rows:
                item = dict(row)

                item["unit_price"] = float(item["unit_price"])
                item["total_price"] = float(item["total_price"])

                item["sale_date"] = item["sale_date"].isoformat(
                    sep=" ", timespec="seconds"
                )

                sales.append(item)

        return jsonify({
            "success": True,
            "sales": sales
        }), 200

    except Exception:
        app.logger.exception("PostgreSQL sales history error")

        return jsonify({
            "success": False,
            "message": "Satis gecmisi alinamadi."
        }), 500

# ==========================================
# GÜNLÜK SATIŞ RAPORU API
# ==========================================


def pg_sales_report(start, end, include_top=False):
    from sqlalchemy import text
    from web.postgres_db import get_connection as pg_connection

    params = {"start": start, "end": end}

    with pg_connection() as conn:

        summary = conn.execute(text("""
            WITH selected_sales AS (
                SELECT sale_id, total_amount
                FROM public.sales
                WHERE sale_date >= CAST(:start AS date)
                  AND sale_date < CAST(:end AS date) + INTERVAL '1 day'
                  AND status = 'completed'
            )
            SELECT
                COUNT(*) AS total_sales,
                COALESCE(SUM(total_amount), 0) AS total_revenue,
                (
                    SELECT COALESCE(SUM(si.quantity), 0)
                    FROM public.sale_items si
                    JOIN selected_sales ss
                        ON ss.sale_id = si.sale_id
                ) AS total_quantity
            FROM selected_sales
        """), params).mappings().one()

        result = {
            "success": True,
            "total_sales": int(summary["total_sales"]),
            "total_quantity": int(summary["total_quantity"]),
            "total_revenue": float(summary["total_revenue"])
        }

        if include_top:

            top = conn.execute(text("""
                SELECT
                    p.name AS product_name,
                    SUM(si.quantity) AS quantity
                FROM public.sale_items si
                JOIN public.sales s
                    ON s.sale_id = si.sale_id
                JOIN public.products p
                    ON p.product_id = si.product_id
                WHERE s.sale_date >= CAST(:start AS date)
                  AND s.sale_date < CAST(:end AS date) + INTERVAL '1 day'
                  AND s.status = 'completed'
                GROUP BY p.product_id, p.name
                ORDER BY quantity DESC, p.name ASC, p.product_id ASC
                LIMIT 1
            """), params).mappings().one_or_none()

            result["top_product"] = dict(top) if top else None

    return result


@app.route("/api/reports/daily", methods=["GET"])
def get_daily_report():
    from datetime import date

    try:
        today = date.today()

        result = pg_sales_report(
            today, today, include_top=True
        )

        result["date"] = today.isoformat()

        return jsonify(result), 200

    except Exception:
        app.logger.exception("PostgreSQL daily report error")

        return jsonify({
            "success": False,
            "message": "Gunluk satis raporu alinamadi."
        }), 500

    
# ==========================================
# TARIH ARALIKLI SATIS RAPORU API
# ==========================================

@app.route("/api/reports/range", methods=["GET"])
def get_range_report():
    from datetime import date

    start_date = request.args.get("start_date", "")
    end_date = request.args.get("end_date", "")

    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)

    except ValueError:
        return jsonify({
            "success": False,
            "message": "Tarih formati YYYY-MM-DD olmalidir."
        }), 400

    if start > end:
        return jsonify({
            "success": False,
            "message": "Baslangic tarihi bitis tarihinden sonra olamaz."
        }), 400

    try:
        result = pg_sales_report(start, end)

        result["start_date"] = start.isoformat()
        result["end_date"] = end.isoformat()

        return jsonify(result), 200

    except Exception:
        app.logger.exception("PostgreSQL range report error")

        return jsonify({
            "success": False,
            "message": "Satis raporu olusturulamadi."
        }), 500

    
# ==========================================
# ECZANE AYARLARI API
# ==========================================

@app.route("/api/settings", methods=["GET"])
def get_settings():
    from web.settings_service import read_settings

    try:
        response = jsonify({
            "success": True,
            "settings": read_settings()
        })

        response.headers["Cache-Control"] = "no-store"
        return response, 200

    except Exception:
        app.logger.exception("Settings read failed")

        return jsonify({
            "success": False,
            "message": "Ayarlar al\u0131namad\u0131."
        }), 500


@app.route("/api/settings", methods=["POST"])
def save_settings():
    from web.settings_service import (
        update_settings,
        SettingsError
    )

    try:
        data = request.get_json(silent=True)

        settings = update_settings(
            data,
            g.current_user["user_id"]
        )

        return jsonify({
            "success": True,
            "message": "Ayarlar kaydedildi.",
            "settings": settings
        }), 200

    except SettingsError as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except PermissionError:

        return jsonify({
            "success": False,
            "message": "Yonetici yetkisi gereklidir."
        }), 403

    except Exception:
        app.logger.exception("Settings update failed")

        return jsonify({
            "success": False,
            "message": "Ayarlar kaydedilemedi."
        }), 500



@app.route("/api/categories", methods=["GET"])
def get_categories():
    from sqlalchemy import text
    from web.postgres_db import get_connection as pg_connection

    try:
        with pg_connection() as conn:
            categories = conn.execute(text("""
                SELECT DISTINCT category
                FROM public.products
                WHERE category IS NOT NULL
                AND TRIM(category) <> ''
                ORDER BY category
            """)).scalars().all()

        return jsonify({
            "success": True,
            "categories": list(categories)
        }), 200

    except Exception:
        app.logger.exception("Kategori listeleme hatasi")

        return jsonify({
            "success": False,
            "message": "Kategoriler alinamadi."
        }), 500


@app.route("/api/suppliers", methods=["GET"])
def get_suppliers():
    from sqlalchemy import text
    from web.postgres_db import get_connection as pg_connection

    try:
        with pg_connection() as conn:
            rows = conn.execute(text("""
                SELECT supplier_id, name
                FROM public.suppliers
                ORDER BY name
            """)).mappings().all()

        return jsonify({
            "success": True,
            "suppliers": [dict(row) for row in rows]
        }), 200

    except Exception:
        app.logger.exception("Tedarikci listeleme hatasi")

        return jsonify({
            "success": False,
            "message": "Tedarikciler alinamadi."
        }), 500






# PostgreSQL prescription API

@app.route("/api/prescriptions", methods=["GET"])
def get_prescriptions():
    from web.prescription_service import list_prescriptions

    try:
        return jsonify({
            "success": True,
            "prescriptions": list_prescriptions(g.current_user)
        }), 200

    except Exception:
        app.logger.exception("Prescription list error")

        return jsonify({
            "success": False,
            "message": "Receteler alinamadi."
        }), 500


@app.route("/api/prescriptions/<int:prescription_id>", methods=["GET"])
def get_prescription_details(prescription_id):
    from web.prescription_service import (
        get_prescription_items,
        PrescriptionError
    )

    try:
        return jsonify({
            "success": True,
            "items": get_prescription_items(prescription_id, g.current_user)
        }), 200

    except PrescriptionError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), error.status

    except Exception:
        app.logger.exception("Prescription details error")

        return jsonify({
            "success": False,
            "message": "Recete detaylari alinamadi."
        }), 500


@app.route("/api/prescriptions", methods=["POST"])
def add_prescription():
    from web.prescription_service import (
        create_prescription,
        PrescriptionError
    )

    try:
        data = request.get_json(silent=True)

        result = create_prescription(
            data,
            user_id=g.current_user["user_id"]
        )

        return jsonify(result), 201

    except PrescriptionError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), error.status

    except Exception:
        app.logger.exception("Prescription creation error")

        return jsonify({
            "success": False,
            "message": "Recete olusturulamadi."
        }), 500


def process_prescription_status(
    prescription_id, target_status
):
    from web.prescription_service import (
        change_prescription_status,
        PrescriptionError
    )

    try:
        result = change_prescription_status(
            prescription_id,
            target_status,
            user_id=g.current_user["user_id"]
        )

        return jsonify(result), 200

    except PrescriptionError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), error.status

    except Exception:
        app.logger.exception("Prescription status error")

        return jsonify({
            "success": False,
            "message": "Recete durumu guncellenemedi."
        }), 500


@app.route(
    "/api/prescriptions/<int:prescription_id>/complete",
    methods=["POST"]
)
def complete_prescription(prescription_id):

    return process_prescription_status(
        prescription_id,
        "completed"
    )


@app.route(
    "/api/prescriptions/<int:prescription_id>/cancel",
    methods=["POST"]
)
def cancel_prescription(prescription_id):

    return process_prescription_status(
        prescription_id,
        "cancelled"
    )





from web.staff_service import (
    StaffError,
    list_staff,
    create_staff,
    update_staff,
    set_staff_status
)


def staff_api_response(operation, *args, status=200):

    try:
        result = operation(*args)
        return jsonify(result), status

    except StaffError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), error.status

    except Exception:
        app.logger.error("Staff operation failed")

        return jsonify({
            "success": False,
            "message": "Personel islemi tamamlanamadi."
        }), 500


@app.route("/api/staff", methods=["GET"])
def get_staff():

    def operation(actor_id):
        return {
            "success": True,
            "staff": list_staff(actor_id)
        }

    return staff_api_response(
        operation,
        g.current_user["user_id"]
    )


@app.route("/api/staff", methods=["POST"])
def add_staff():

    return staff_api_response(
        create_staff,
        request.get_json(silent=True),
        g.current_user["user_id"],
        status=201
    )


@app.route("/api/staff/<int:user_id>", methods=["PUT"])
def edit_staff(user_id):

    return staff_api_response(
        update_staff,
        user_id,
        request.get_json(silent=True),
        g.current_user["user_id"]
    )


@app.route("/api/staff/<int:user_id>/status", methods=["PATCH"])
def change_staff_status(user_id):

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Gecersiz istek."
        }), 400

    return staff_api_response(
        set_staff_status,
        user_id,
        data.get("is_active"),
        g.current_user["user_id"]
    )




from web.history_service import (
    list_audit_history,
    list_query_history
)


def history_api_response(operation):

    page = request.args.get("page", 1, type=int)
    limit = request.args.get("limit", 100, type=int)

    if not 1 <= page <= 1000000 or not 1 <= limit <= 200:
        return jsonify({
            "success": False,
            "message": "Invalid pagination."
        }), 400

    try:

        response = operation(
            g.current_user,
            page,
            limit
        )

        result = jsonify(response)
        result.headers["Cache-Control"] = "no-store"

        return result

    except PermissionError:

        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    except Exception:

        app.logger.error("History retrieval failed")

        return jsonify({
            "success": False,
            "message": "Gecmis kayitlari getirilemedi."
        }), 500


@app.route("/api/history/audit", methods=["GET"])
def get_audit_history():

    return history_api_response(list_audit_history)


@app.route("/api/history/queries", methods=["GET"])
def get_query_history():

    return history_api_response(list_query_history)


from web.report_routes import register_report_routes
register_report_routes(app)

from web.package_routes import register_package_routes
register_package_routes(app)

from web.permission_routes import register_permission_routes
register_permission_routes(app)

from web.integration_routes import register_integration_routes
register_integration_routes(app)

# Temporary database migration protection


@app.before_request
def integration_write_guard():

    # AI sorguları MCP üzerinden salt okunur çalışır.
    if (
        request.endpoint == "query"
        and request.method == "POST"
    ):
        return None

    if (
        (request.endpoint, request.method) in {
            ("auth.login", "POST"),
            ("auth.logout", "POST")
        }
    ):
        return None

    if not request.path.startswith("/api/"):
        return None

    if request.method not in (
        "POST", "PUT", "PATCH", "DELETE"
    ):
        return None

    if (
        (request.endpoint, request.method) in {
            ("add_product", "POST"),
            ("update_product", "PUT"),
            ("delete_product", "DELETE"),
            ("create_sale", "POST"),
            ("refund_sale", "POST"),
            ("add_customer", "POST"),
            ("update_customer", "PUT"),
            ("delete_customer", "DELETE"),
            ("add_prescription", "POST"),
            ("complete_prescription", "POST"),
            ("cancel_prescription", "POST"),
            ("add_staff", "POST"),
            ("edit_staff", "PUT"),
            ("change_staff_status", "PATCH"),
            ("generate_management_report", "POST"),
            ("generate_ai_report", "POST"),
            ("scan_package", "POST"),
            ("register_existing_package_api", "POST"),
            ("receive_package_api", "POST"),
            ("return_package_api", "POST"),
            ("reserve_package_api", "POST"),
            ("release_reservation_api", "POST"),
            ("save_settings", "POST"),
            ("save_user_permissions_api", "PUT"),
            ("preview_integration_api", "POST"),
            ("apply_integration_api", "POST"),
        }
    ):
        from web.postgres_db import get_engine

        database = get_engine().url.database

        if database == "pharmacy_test":
            return None

        # Allow only report generation on the main database.
        if (
            database == "pharmacy_db"
            and (request.endpoint, request.method) in {
                ("generate_management_report", "POST"),
                ("generate_ai_report", "POST"),
            }
        ):
            return None

    return jsonify({
        "success": False,
        "message": (
            "Veritabani entegrasyonu devam ediyor. "
            "Bu yazma islemi gecici olarak kapatildi."
        )
    }), 503


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=True)
