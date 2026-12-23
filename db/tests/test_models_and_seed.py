"""Model kısıtları ve sentetik veri testleri (gerçek PostgreSQL test veritabanı)."""
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Base, Payment, Product, Sale, SaleItem, StockMovement, User

pytestmark = pytest.mark.db


def q(engine, sql):
    with engine.connect() as c:
        return c.exec_driver_sql(sql).scalar_one()


def test_all_13_tables_exist(db):
    assert len(Base.metadata.tables) == 13
    names = {r[0] for r in db.connect().exec_driver_sql(
        "select tablename from pg_tables where schemaname='public'").fetchall()}
    assert set(Base.metadata.tables) <= names


def test_seed_is_idempotent(db):
    from app.db.seed import seed_database
    before = q(db, "select (select count(*) from products)+(select count(*) from sales)+(select count(*) from users)")
    assert seed_database(db) is False  # ikinci çalıştırma hiçbir şey eklemez
    after = q(db, "select (select count(*) from products)+(select count(*) from sales)+(select count(*) from users)")
    assert before == after


def test_seed_requires_password_env(db, monkeypatch):
    from app.db.seed import seed_database
    monkeypatch.delenv("SEED_DEFAULT_PASSWORD")
    with pytest.raises(RuntimeError):
        seed_database(db)


def test_passwords_are_hashed_not_plain(db):
    import os
    with Session(db) as s:
        for u in s.scalars(select(User)):
            assert u.password_hash != os.environ["SEED_DEFAULT_PASSWORD"]
            assert u.password_hash.startswith(("scrypt:", "pbkdf2:"))


def test_barcodes_are_text_and_keep_leading_zero(db):
    with Session(db) as s:
        barcodes = [p.barcode for p in s.scalars(select(Product))]
    assert barcodes and all(isinstance(b, str) and b.startswith("0") for b in barcodes)
    assert len(set(barcodes)) == len(barcodes)


def test_every_sale_has_exactly_one_payment(db):
    assert q(db, "select count(*) from sales s where (select count(*) from payments p where p.sale_id=s.sale_id) <> 1") == 0


def test_sale_totals_equal_item_sums(db):
    assert q(db, """select count(*) from sales s where s.total_amount <>
                    (select sum(line_total) from sale_items i where i.sale_id=s.sale_id)""") == 0


def test_stock_equals_sum_of_movements_and_never_negative(db):
    assert q(db, """select count(*) from products p where p.stock_quantity <>
                    coalesce((select sum(quantity) from stock_movements m where m.product_id=p.product_id),0)""") == 0
    assert q(db, """select count(*) from (select sum(quantity) over (partition by product_id
                    order by movement_date, movement_id) r from stock_movements) x where r < 0""") == 0


def test_seed_supports_report_scenarios(db):
    assert q(db, "select count(*) from products where stock_quantity < min_stock_level") > 0       # kritik stok
    assert q(db, "select count(*) from products where expiry_date between current_date and current_date + 60") > 0
    assert q(db, "select count(distinct payment_method) from payments") >= 2
    assert q(db, "select count(*) from sales where customer_id is null") > 0                        # müşterisiz satış
    assert q(db, "select count(*) from prescription_items where sgk_covered_amount > 0") > 0


def test_second_payment_for_same_sale_is_rejected(db):
    sale_id = q(db, "select sale_id from sales limit 1")
    with pytest.raises(IntegrityError):
        with Session(db) as s, s.begin():
            s.add(Payment(sale_id=sale_id, payment_method="cash"))


@pytest.mark.parametrize("bad", [
    dict(stock_quantity=-1),
    dict(price=Decimal("-1.00")),
])
def test_product_check_constraints(db, bad):
    base = dict(name="X", barcode="0000000000001", category="Test", stock_quantity=1, min_stock_level=1, price=Decimal("1.00"))
    base.update(bad)
    with pytest.raises(IntegrityError):
        with Session(db) as s, s.begin():
            s.add(Product(**base))


def test_line_total_must_equal_quantity_times_price(db):
    sid = q(db, "select sale_id from sales limit 1")
    pid = q(db, "select product_id from products limit 1")
    with pytest.raises(IntegrityError):
        with Session(db) as s, s.begin():
            s.add(SaleItem(sale_id=sid, product_id=pid, quantity=2, unit_price=Decimal("10.00"), line_total=Decimal("99.00")))


def test_invalid_enum_values_rejected(db):
    uid = q(db, "select user_id from users limit 1")
    with pytest.raises(IntegrityError):
        with Session(db) as s, s.begin():
            s.add(Sale(total_amount=Decimal("1.00"), status="weird", user_id=uid))
    pid = q(db, "select product_id from products limit 1")
    with pytest.raises(IntegrityError):  # satış hareketi pozitif olamaz
        with Session(db) as s, s.begin():
            s.add(StockMovement(product_id=pid, movement_type="sale", quantity=5))


def test_foreign_keys_enforced(db):
    with pytest.raises(IntegrityError):
        with Session(db) as s, s.begin():
            s.add(SaleItem(sale_id=-1, product_id=-1, quantity=1, unit_price=Decimal("1"), line_total=Decimal("1")))


# ---------------------------------------------------------------------------
# Müşteri iletişim verisi (sentetik): telefon, e-posta, not, kayıt tarihi
# ---------------------------------------------------------------------------

def test_every_customer_has_phone_and_created_at(db):
    assert q(db, "select count(*) from customers") > 0
    assert q(db, "select count(*) from customers where phone is null") == 0
    assert q(db, "select count(*) from customers where created_at is null") == 0


def test_customer_emails_filled_according_to_fill_rate(db):
    from app.db.synthetic_contacts import EMAIL_FILL_RATE
    nulls = q(db, "select count(*) from customers where email is null")
    if EMAIL_FILL_RATE >= 1.0:
        assert nulls == 0
    else:
        assert 0 < nulls < q(db, "select count(*) from customers")


def test_customer_phone_and_email_formats_match_web_rules(db):
    # web/app.py: telefon 05 + 9 rakam; e-posta x@y.z, en çok 254 karakter
    assert q(db, "select count(*) from customers where phone !~ '^05[0-9]{9}$'") == 0
    assert q(db, "select count(*) from customers where email is not null and email !~ '^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$'") == 0
    assert q(db, "select count(*) from customers where length(email) > 254 or length(notes) > 500") == 0


def test_customer_phone_and_email_are_unique(db):
    assert q(db, "select count(*) - count(distinct phone) from customers") == 0
    assert q(db, "select count(email) - count(distinct email) from customers") == 0


def test_customer_emails_use_reserved_example_domain(db):
    assert q(db, "select count(*) from customers where email is not null and email !~ '@example\\.com$'") == 0


def test_customer_notes_are_optional_but_present_for_some(db):
    total = q(db, "select count(*) from customers")
    filled = q(db, "select count(notes) from customers")
    assert 0 < filled < total


def test_customers_registered_before_any_sale_or_prescription(db):
    assert q(db, "select count(*) from customers where created_at >= (select min(sale_date) from sales)") == 0
    assert q(db, "select count(*) from customers where created_at::date >= (select min(prescription_date) from prescriptions)") == 0


def test_contact_data_does_not_change_the_rest_of_the_seed(db):
    # İletişim verisi ana rastgele akışı kullanmaz; satış/stok tutarlılığı bozulmamış olmalı
    assert q(db, """select count(*) from sales s where s.total_amount <>
                    (select sum(line_total) from sale_items i where i.sale_id=s.sale_id)""") == 0
    assert q(db, """select count(*) from products p where p.stock_quantity <>
                    coalesce((select sum(quantity) from stock_movements m where m.product_id=p.product_id),0)""") == 0


# --- backfill betiği: veri kaybettirmez, dolu alana dokunmaz, tekrarlanabilir ---

@pytest.fixture
def blank_customers(db):
    """Boş iletişim alanlı 3 geçici müşteri + 1 'elle girilmiş' (dolu) müşteri; test sonunda silinir."""
    from app.db.models import Customer
    with Session(db) as s, s.begin():
        rows = [Customer(first_name="Geçici", last_name=f"Test{i}", insurance_status="none") for i in range(3)]
        manual = Customer(first_name="Elle", last_name="Girilmiş", insurance_status="none",
                          phone="05321234567", email="gercek@ornek.com", notes="elle yazılmış not")
        s.add_all(rows + [manual])
        s.flush()
        ids = [r.customer_id for r in rows] + [manual.customer_id]
    yield ids
    with db.begin() as conn:
        conn.exec_driver_sql("delete from customers where customer_id = any(%s)", (ids,))


def _row(db, cid):
    with db.connect() as c:
        return c.exec_driver_sql("select phone, email, notes, created_at from customers where customer_id=%s", (cid,)).one()


def test_backfill_dry_run_writes_nothing(db, blank_customers):
    from scripts.backfill_customer_contacts import run
    counts = run(apply=False, up_to_id=None)
    assert counts["customers_changed"] >= 3 and counts["phone"] >= 3
    assert _row(db, blank_customers[0])[0] is None   # hiçbir şey kaydedilmedi


def test_backfill_apply_fills_blanks_and_keeps_manual_values(db, blank_customers):
    from scripts.backfill_customer_contacts import run
    run(apply=True, up_to_id=None)
    blank, manual = _row(db, blank_customers[0]), _row(db, blank_customers[3])
    assert blank[0] and blank[1] and blank[3]                                   # dolduruldu
    assert manual[:3] == ("05321234567", "gercek@ornek.com", "elle yazılmış not")  # elle girilene dokunulmadı


def test_backfill_second_run_changes_nothing(db, blank_customers):
    from scripts.backfill_customer_contacts import run
    run(apply=True, up_to_id=None)
    again = run(apply=True, up_to_id=None)
    assert again["customers_changed"] == 0 and again["phone"] == 0 and again["email"] == 0


def test_backfill_up_to_id_protects_newer_customers(db, blank_customers):
    from scripts.backfill_customer_contacts import run
    run(apply=True, up_to_id=min(blank_customers) - 1)
    assert _row(db, blank_customers[0])[0] is None


def test_backfill_apply_requires_matching_database_confirmation(db, monkeypatch, capsys):
    from scripts import backfill_customer_contacts as bf
    # kapsam (--up-to-id) verilmiş olsun ki test yalnızca VERİTABANI ONAYINI sınasın
    monkeypatch.setattr("sys.argv", ["backfill", "--apply", "--up-to-id", "1", "--confirm-database", "yanlis_db"])
    assert bf.main() == 2
    monkeypatch.setattr("sys.argv", ["backfill", "--apply", "--up-to-id", "1"])
    assert bf.main() == 2
    assert "--confirm-database" in capsys.readouterr().err


def test_backfill_output_never_prints_contact_values(db, blank_customers, monkeypatch, capsys):
    from scripts import backfill_customer_contacts as bf
    monkeypatch.setattr("sys.argv", ["backfill"])  # kuru çalışma
    assert bf.main() == 0
    out = capsys.readouterr().out
    assert "@example.com" not in out and "0500" not in out and "KURU ÇALIŞMA" in out


def test_backfill_late_created_at_needs_explicit_flag_and_up_to_id(db, blank_customers):
    from datetime import datetime
    from scripts.backfill_customer_contacts import run
    with db.begin() as conn:  # seed anının zamanı gibi 'şimdi' ile dolmuş kayıt tarihi
        conn.exec_driver_sql("update customers set created_at = now() where customer_id = %s", (blank_customers[0],))
    # bayrak yok: tarih korunur ama tespit edilir
    counts = run(apply=True, up_to_id=None)
    assert counts["late_created_at"] >= 1
    assert _row(db, blank_customers[0])[3].date() >= datetime.now().date().replace(day=1)  # hâlâ 'şimdi'
    # bayrak up_to_id olmadan reddedilir
    with pytest.raises(ValueError):
        run(apply=True, up_to_id=None, fix_late_created_at=True)
    # bayrak + up_to_id: düzeltilir; kapsam dışı kalan müşteriye dokunulmaz
    run(apply=True, up_to_id=max(blank_customers), fix_late_created_at=True)
    assert _row(db, blank_customers[0])[3].date() < q(db, "select min(sale_date)::date from sales")   # ilk satıştan ÖNCE


def test_backfill_apply_requires_explicit_scope(db, blank_customers, monkeypatch, capsys):
    from scripts import backfill_customer_contacts as bf
    # sınır (--up-to-id) veya --all-customers verilmeden --apply reddedilir ve HİÇBİR ŞEY yazılmaz
    monkeypatch.setattr("sys.argv", ["backfill", "--apply", "--confirm-database", "pharmacy_test"])
    assert bf.main() == 2
    assert "--up-to-id" in capsys.readouterr().err
    assert _row(db, blank_customers[0])[0] is None
    # --fix-late-created-at, --up-to-id olmadan reddedilir
    monkeypatch.setattr("sys.argv", ["backfill", "--fix-late-created-at"])
    assert bf.main() == 2
