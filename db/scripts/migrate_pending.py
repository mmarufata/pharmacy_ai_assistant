"""Eksik migration'ları (003-006) VERİ SİLMEDEN, tek transaction içinde uygular.

Neden var?
  * setup_db.py (create_all) mevcut tablolara sütun eklemez; 004/005/006 modellerde yoktur.
  * migrate_db.py yalnızca 001/002'yi ve yalnızca 'pharmacy_test' için uygular.
  * 004 ve 005 tekrar çalıştırılamaz (IF NOT EXISTS yok), bu yüzden önce durum denetlenir.

Kullanım (db/ klasöründen):
  python -m scripts.migrate_pending            # KURU ÇALIŞMA: sadece neyin eksik olduğunu gösterir
  python -m scripts.migrate_pending --apply --confirm-database pharmacy_db
                                               # eksikleri uygular (hata olursa hepsi geri alınır)

Güvenlik: yalnızca pharmacy_db / pharmacy_test üzerinde çalışır. --apply için, bağlanılan
veritabanının adı --confirm-database ile AYNEN yazılmalıdır; böylece yanlış veritabanında
yanlışlıkla uygulama yapılamaz.

Bağlantı: DATABASE_URL ortam değişkeni veya db/.env. Çalıştırmadan önce pg_dump ile yedek alın.
"""

import argparse
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
LOCK_ID = 74455968  # migrate_db.py'deki kilitten (74455967) farklı

APPLIED, MISSING, PARTIAL = "applied", "missing", "partial"

# web/postgres_db.py'nin kabul ettiği adlarla aynı; başka bir veritabanında çalışmayı reddeder.
ALLOWED_DATABASES = frozenset({"pharmacy_db", "pharmacy_test"})


def _columns(conn, table):
    rows = conn.execute(text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = :t
    """), {"t": table}).scalars().all()
    return set(rows)


def _table_exists(conn, table):
    return conn.execute(
        text("SELECT to_regclass(:n) IS NOT NULL"), {"n": f"public.{table}"}
    ).scalar_one()


def _constraint_names(conn, table):
    return set(conn.execute(text("""
        SELECT conname FROM pg_constraint
        WHERE conrelid = to_regclass(:n)
    """), {"n": f"public.{table}"}).scalars().all())


def _index_exists(conn, name):
    return conn.execute(text("""
        SELECT EXISTS (SELECT 1 FROM pg_indexes
                       WHERE schemaname = 'public' AND indexname = :i)
    """), {"i": name}).scalar_one()


def _run_file(conn, filename):
    source = (MIGRATIONS_DIR / filename).read_text(encoding="utf-8-sig")
    source = "\n".join(
        line for line in source.splitlines() if not line.strip().startswith("--")
    )
    for statement in source.split(";"):
        statement = statement.strip()
        if statement:
            conn.exec_driver_sql(statement)


# ---- Her migration için: durum denetimi + uygulama --------------------------------

def state_003(conn):
    have = _columns(conn, "users")
    want = {"is_active", "created_at", "deactivated_at"}
    return APPLIED if want <= have else MISSING if not (want & have) else PARTIAL


def apply_003(conn):
    _run_file(conn, "003_staff_account_management.sql")  # IF NOT EXISTS'li, güvenli


REPORT_COLS = {"period_start", "period_end", "generation_source",
               "report_data", "schedule_key"}
REPORT_CONSTRAINTS = {"report_archive_period_check", "report_archive_source_check",
                      "report_archive_data_check", "report_archive_complete_check"}


def state_004(conn):
    have = _columns(conn, "report_history")
    constraints = _constraint_names(conn, "report_history")
    index = _index_exists(conn, "report_archive_schedule_unique")
    if not (REPORT_COLS & have) and not (REPORT_CONSTRAINTS & constraints) and not index:
        return MISSING
    if REPORT_COLS <= have and REPORT_CONSTRAINTS <= constraints and index:
        return APPLIED
    return PARTIAL


def apply_004(conn):
    _run_file(conn, "004_report_archive.sql")


SETTINGS_COLS = {"id", "pharmacy_name", "pharmacy_phone", "pharmacy_email",
                 "critical_stock_limit", "expiry_warning_days",
                 "weekly_report", "monthly_report", "updated_at"}


def state_005(conn):
    """Migration 005 durumunu kontrol eder.

    - settings tablosu yoksa: MISSING
    - Beklenen sütunlar eksikse: PARTIAL
    - Tablo ve sütunlar tam, id=1 kaydı varsa: APPLIED
    - Tablo ve sütunlar tam, id=1 kaydı yoksa: MISSING (apply_005 yalnızca satırı ekler)
    """
    if not _table_exists(conn, "settings"):
        return MISSING

    if not SETTINGS_COLS <= _columns(conn, "settings"):
        return PARTIAL

    has_default_row = conn.execute(text("""
        SELECT EXISTS (
            SELECT 1
            FROM public.settings
            WHERE id = 1
        )
    """)).scalar_one()

    return APPLIED if has_default_row else MISSING


def apply_005(conn):
    if not _table_exists(conn, "settings"):
        _run_file(conn, "005_application_settings.sql")
    else:  # tablo var ama id=1 satırı yok: yalnızca satırı ekle
        conn.exec_driver_sql(
            "INSERT INTO public.settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )


def state_006(conn):
    if not _table_exists(conn, "ai_report_history"):
        return MISSING
    need = {"report_id", "user_id", "title", "report_status", "report_data", "created_at"}
    return APPLIED if need <= _columns(conn, "ai_report_history") else PARTIAL


def apply_006(conn):
    _run_file(conn, "006_ai_report_history.sql")  # IF NOT EXISTS'li, güvenli


STEPS = [
    ("003_staff_account_management", state_003, apply_003),
    ("004_report_archive", state_004, apply_004),
    ("005_application_settings", state_005, apply_005),
    ("006_ai_report_history", state_006, apply_006),
]


def preflight(conn):
    """001/002 bu betiğin işi değil (checksum'lı migrate_db.py kullanır); yoksa dur."""
    problems = []
    for table in ("users", "products", "customers", "report_history"):
        if not _table_exists(conn, table):
            problems.append(f"public.{table} tablosu yok (önce scripts.setup_db çalıştırın).")
    if problems:
        return problems
    if not {"is_active", "deleted_at"} <= _columns(conn, "products"):
        problems.append("001 uygulanmamış (products.is_active/deleted_at yok): "
                        "scripts/migrate_db.py ile uygulayın.")
    if not {"phone", "email", "notes", "created_at"} <= _columns(conn, "customers"):
        problems.append("002 uygulanmamış (customers iletişim sütunları yok): "
                        "scripts/migrate_db.py ile uygulayın.")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true",
                        help="Eksik migration'ları uygula (varsayılan: sadece göster).")
    parser.add_argument("--confirm-database", metavar="AD",
                        help="--apply için zorunlu: bağlanılan veritabanının adı (örn. pharmacy_db).")
    args = parser.parse_args()

    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("HATA: DATABASE_URL tanımlı değil.", file=sys.stderr)
        return 1

    engine = create_engine(url)
    with engine.connect() as conn:
        db = conn.execute(text("SELECT current_database()")).scalar_one()
        print(f"Veritabanı: {db}")

        if db not in ALLOWED_DATABASES:
            print(f"HATA: '{db}' izin verilen veritabanları arasında değil "
                  f"({', '.join(sorted(ALLOWED_DATABASES))}).", file=sys.stderr)
            return 1

        if args.apply and args.confirm_database != db:
            print(f"HATA: --apply için bağlandığınız veritabanını onaylayın: "
                  f"--confirm-database {db}\n"
                  f"(Bu veritabanı doğru değilse DATABASE_URL'i kontrol edin.)",
                  file=sys.stderr)
            return 1

        problems = preflight(conn)
        if problems:
            for p in problems:
                print("HATA:", p, file=sys.stderr)
            return 1

        plan = [(name, state(conn), apply) for name, state, apply in STEPS]
        for name, status, _ in plan:
            print(f"  {name:<32} {status}")

        partial = [n for n, s, _ in plan if s == PARTIAL]
        if partial:
            print("\nHATA: Kısmen uygulanmış migration var: " + ", ".join(partial) +
                  "\nOtomatik düzeltme güvenli değil; şemayı elle inceleyin.", file=sys.stderr)
            return 1

        todo = [(n, a) for n, s, a in plan if s == MISSING]
        if not todo:
            print("\nYapılacak bir şey yok, şema güncel.")
            return 0
        if not args.apply:
            print("\nKURU ÇALIŞMA: uygulanacaklar: " + ", ".join(n for n, _ in todo) +
                  "\nUygulamak için --apply ekleyin (önce yedek alın).")
            return 0

        conn.rollback()  # okuma transaction'ını kapat; uygulama için temiz başla
        with conn.begin():
            conn.execute(text("SET LOCAL lock_timeout = '5s'"))
            conn.execute(text("SELECT pg_advisory_xact_lock(:i)"), {"i": LOCK_ID})
            for name, apply in todo:
                # Kilidi aldıktan sonra durumu yeniden doğrula (yarış durumuna karşı)
                current = dict((n, s) for n, s, _ in
                               [(n, st(conn), a) for n, st, a in STEPS])[name]
                if current != MISSING:
                    print(f"  {name}: kilit sonrası durum '{current}', atlandı.")
                    continue
                apply(conn)
                print(f"  {name}: uygulandı")
            final = {n: st(conn) for n, st, _ in STEPS}
            bad = {n: s for n, s in final.items() if s != APPLIED}
            if bad:
                raise RuntimeError(f"Uygulama sonrası doğrulama başarısız: {bad}")
        print("\nTamam: tüm migration'lar uygulandı ve doğrulandı.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())