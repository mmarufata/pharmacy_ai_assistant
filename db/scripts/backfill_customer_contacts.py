"""Mevcut veritabanındaki müşterilerin BOŞ iletişim alanlarını (telefon, e-posta, not, kayıt tarihi) SENTETİK
veriyle doldurur. Veri SİLMEZ ve dolu alanların üzerine YAZMAZ; yalnızca NULL olan alanlara değer yazar.

Neden var?
  * seed_db.py veri zaten varsa hiçbir şey yapmaz; yani 002 migration'ından ÖNCE seed edilmiş bir
    veritabanındaki müşteriler boş telefon/e-posta ile kalır.
  * --reset ile baştan seed etmek TÜM veriyi siler; bu betik onun veri kaybetmeyen alternatifidir.

Kullanım (db/ klasöründen):
  python -m scripts.backfill_customer_contacts
        # KURU ÇALIŞMA (varsayılan): neyin doldurulacağını sayar, hiçbir şey yazmaz
  python -m scripts.backfill_customer_contacts --apply --confirm-database pharmacy_db --up-to-id 300
        # uygular (tek transaction; hata olursa hepsi geri alınır). --apply için --up-to-id N VEYA
        # --all-customers zorunludur: sınırı unutarak gerçek müşterilere sahte veri yazılması engellenir.
  Seçenekler:
    --up-to-id 300          yalnızca customer_id <= 300 olan (seed ile gelen) müşterilere dokunur
    --fix-late-created-at   kayıt tarihi ilk satıştan SONRA olan müşterilerin tarihini de düzeltir. Eski seed,
                            migration'dan sonra çalıştıysa created_at "seed anının zamanı" olarak dolu kalır
                            (NULL olmaz). Gerçek kayıtları ezmemek için YALNIZCA --up-to-id ile birlikte kullanılır.

!! UYARI: Bu betik GERÇEK müşteri verisi için değildir. Boş telefonu olan HER müşteriye sahte numara yazar.
   Arayüzden elle eklenmiş gerçek kayıtlar varsa --up-to-id ile yalnızca seed aralığını seçin.
   Çalıştırmadan önce pg_dump ile yedek alın (ekip kuralı).

Güvenlik: yalnızca pharmacy_db / pharmacy_test üzerinde çalışır; --apply için bağlanılan veritabanının adı
--confirm-database ile AYNEN yazılmalıdır. Çıktıya hiçbir telefon/e-posta DEĞERİ yazdırılmaz, yalnızca sayılar.
"""
import argparse
import sys
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Customer, Prescription, Sale
from app.db.session import get_app_engine
from app.db.synthetic_contacts import fill_customer_contacts

ALLOWED_DATABASES = frozenset({"pharmacy_db", "pharmacy_test"})


def history_start(session: Session) -> date:
    """Kayıt tarihleri bu günden ÖNCE olsun: mevcut en eski satış/reçete tarihi (yoksa bugün)."""
    first_sale = session.scalar(select(func.min(Sale.sale_date)))
    first_presc = session.scalar(select(func.min(Prescription.prescription_date)))
    candidates = [d for d in (first_sale.date() if first_sale else None, first_presc, date.today()) if d]
    return min(candidates)


def run(apply: bool, up_to_id: int | None, fix_late_created_at: bool = False) -> dict:
    """Doldurma işlemini yapar. apply=False ise hiçbir şey kaydedilmez (rollback)."""
    if fix_late_created_at and up_to_id is None:
        raise ValueError("fix_late_created_at yalnızca up_to_id ile birlikte kullanılabilir")
    engine = get_app_engine()
    with Session(engine) as session:
        customers = list(session.scalars(select(Customer).order_by(Customer.customer_id)))
        before = history_start(session)
        in_scope = [c for c in customers if up_to_id is None or c.customer_id <= up_to_id]
        # kayıt tarihi ilk satıştan sonra olan müşteriler (tipik neden: seed anının zamanı varsayılan olarak yazılmış)
        late = [c for c in in_scope if c.created_at is not None and c.created_at.date() >= before]
        if fix_late_created_at:
            for c in late:
                c.created_at = None  # aşağıdaki doldurma yeni sentetik tarihi yazar
        counts = fill_customer_contacts(customers, before=before, only_ids_up_to=up_to_id)
        counts["late_created_at"] = len(late)
        counts["late_created_at_fixed"] = fix_late_created_at
        counts["total_customers"] = len(customers)
        counts["history_start"] = before.isoformat()
        if apply:
            session.commit()
        else:
            session.rollback()
    return counts


def main() -> int:
    ap = argparse.ArgumentParser(description="Müşteri iletişim alanlarını sentetik veriyle doldurur (silme yok).")
    ap.add_argument("--apply", action="store_true", help="Değişiklikleri kaydet (yoksa kuru çalışma)")
    ap.add_argument("--confirm-database", help="--apply için bağlanılan veritabanı adı (AYNEN)")
    ap.add_argument("--up-to-id", type=int, help="Yalnızca customer_id <= N olan müşterilere dokun")
    ap.add_argument("--all-customers", action="store_true",
                    help="--apply ile TÜM müşterilere dokun (--up-to-id verilmediğinde açıkça istenmelidir)")
    ap.add_argument("--fix-late-created-at", action="store_true",
                    help="Kayıt tarihi ilk satıştan sonra olan müşterilerin tarihini de düzelt (--up-to-id gerekir)")
    args = ap.parse_args()
    if args.fix_late_created_at and args.up_to_id is None:
        print("HATA: --fix-late-created-at yalnızca --up-to-id ile birlikte kullanılabilir "
              "(arayüzden eklenen gerçek müşterilerin tarihi ezilmesin).", file=sys.stderr)
        return 2

    if args.apply and args.up_to_id is None and not args.all_customers:
        print("HATA: --apply için --up-to-id N (yalnızca seed müşterileri) veya --all-customers belirtin. "
              "Sınır vermezseniz arayüzden eklenmiş GERÇEK müşterilerin boş alanları da sahte veriyle dolar.",
              file=sys.stderr)
        return 2

    db_name = get_app_engine().url.database
    if db_name not in ALLOWED_DATABASES:
        print(f"HATA: '{db_name}' izinli veritabanları arasında değil ({', '.join(sorted(ALLOWED_DATABASES))}).",
              file=sys.stderr)
        return 2
    if args.apply and args.confirm_database != db_name:
        print(f"HATA: --apply için --confirm-database {db_name} yazmalısınız (yanlış veritabanını önlemek için).",
              file=sys.stderr)
        return 2

    counts = run(args.apply, args.up_to_id, args.fix_late_created_at)
    mode = "UYGULANDI" if args.apply else "KURU ÇALIŞMA (hiçbir şey kaydedilmedi)"
    print(f"[{mode}] veritabanı: {db_name} | toplam müşteri: {counts['total_customers']}"
          f" | kayıt tarihleri {counts['history_start']} öncesinde")
    print(f"  güncellenecek/güncellenen müşteri: {counts['customers_changed']}")
    for field in ("phone", "email", "notes", "created_at"):
        print(f"  {field:<10}: {counts[field]} boş alan dolduruldu" if args.apply
              else f"  {field:<10}: {counts[field]} boş alan doldurulacak")
    if counts["late_created_at"] and not counts["late_created_at_fixed"]:
        print(f"  NOT: {counts['late_created_at']} müşterinin kayıt tarihi ilk satıştan SONRA (dokunulmadı). "
              "Seed anının zamanıysa --up-to-id N --fix-late-created-at ile düzeltebilirsiniz.")
    if not args.apply:
        print("Uygulamak için: --apply --confirm-database", db_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
