"""Müşteriler için SENTETİK iletişim verisi: telefon, e-posta, not ve kayıt tarihi.

Hem seed.py (yeni veritabanı) hem de scripts/backfill_customer_contacts.py (mevcut veritabanı) bu modülü
kullanır; böylece aynı müşteri her iki yolda da AYNI değerleri alır.

Tasarım kararları:
  * Değerler kasıtlı olarak belirgin biçimde YAPAY'dır, gerçek bir kişiye ait olamaz:
      - e-posta  : RFC 2606'nın örnek amaçlı ayırdığı 'example.com' alanı
      - telefon  : '0500' + müşteri numarası (sıralı); gerçek bir hat olduğu iddia edilmez
  * Deterministiktir: her müşteri kendi sabit tohumlu rastgele sayı üretecini kullanır. Ana seed'in rastgele
    akışına DOKUNULMAZ; bu yüzden ürün, satış ve stok verileri bu modül eklenmeden öncekiyle aynı kalır.
  * Biçimler web/app.py'nin doğrulamasıyla uyumludur: telefon '05' + 9 rakam (11 hane), e-posta en çok 254
    karakter ve 'x@y.z' biçimi, not en çok 500 karakter.
  * Bu değerler yapay zekâya AÇILMAZ (ai_views.py'de customers hiç yoktur).
"""
import random
import re
from datetime import date, datetime, time, timedelta

CONTACT_SEED = 42

# Doluluk oranları. 1.0 = herkes dolu. Arayüzdeki "boş alan" durumunu denemek için e-postayı 0.8 yapabilirsiniz.
EMAIL_FILL_RATE = 1.0
NOTE_FILL_RATE = 0.25  # not zaten isteğe bağlıdır; herkesin notu olması gerçekçi olmaz

MAX_CUSTOMER_ID_FOR_PHONE = 9_999_999  # '0500' + 7 hane = 11 hane

NOTES = [
    "Aramadan önce mesaj atılsın",
    "Fatura istiyor",
    "Kampanya bildirimi istemiyor",
    "Hafta sonları geliyor",
    "Emanet ürünü var",
    "Ürün teslimini telefonla bildirin",
    "Düzenli müşteri",
    "Kartla ödemeyi tercih ediyor",
    "Poşet istemiyor",
    "Önce eczacıya danışmak istiyor",
]

_TR_TO_ASCII = str.maketrans({
    "ç": "c", "Ç": "c", "ğ": "g", "Ğ": "g", "ı": "i", "İ": "i", "I": "i",
    "ö": "o", "Ö": "o", "ş": "s", "Ş": "s", "ü": "u", "Ü": "u",
})


def _ascii_slug(value: str) -> str:
    """'Şükrü Çelik' -> 'sukru-celik' mantığıyla, e-posta için güvenli küçük harfli ASCII."""
    slug = re.sub(r"[^a-z0-9]+", "", value.translate(_TR_TO_ASCII).lower())
    return slug or "musteri"


def synthetic_phone(customer_id: int) -> str:
    if not 0 < customer_id <= MAX_CUSTOMER_ID_FOR_PHONE:
        raise ValueError("customer_id sentetik telefon biçimi için aralık dışında")
    return f"0500{customer_id:07d}"


def synthetic_email(first_name: str, last_name: str, customer_id: int) -> str:
    # customer_id eklenir: aynı ad-soyadlı iki müşteri aynı adresi almasın
    return f"{_ascii_slug(first_name)}.{_ascii_slug(last_name)}.{customer_id}@example.com"


def contact_values(customer_id: int, first_name: str, last_name: str, before: date) -> dict:
    """Bir müşteri için tüm sentetik iletişim alanlarını üretir (deterministik).

    before: kayıt tarihi bu günden ÖNCE olacak (örn. satış geçmişinin ilk günü); böylece bir müşteri,
            kendisine ait ilk satış/reçeteden sonra 'kayıt olmuş' görünmez.
    """
    rnd = random.Random(f"{CONTACT_SEED}:{customer_id}")
    created_day = before - timedelta(days=rnd.randint(1, 365))
    created_at = datetime.combine(created_day, time(rnd.randint(9, 18), rnd.randint(0, 59), rnd.randint(0, 59)))
    return {
        "phone": synthetic_phone(customer_id),
        "email": synthetic_email(first_name, last_name, customer_id) if rnd.random() < EMAIL_FILL_RATE else None,
        "notes": rnd.choice(NOTES) if rnd.random() < NOTE_FILL_RATE else None,
        "created_at": created_at,
    }


def fill_customer_contacts(customers, before: date, only_ids_up_to: int | None = None,
                           overwrite_created_at: bool = False) -> dict:
    """Verilen Customer nesnelerinin YALNIZCA BOŞ (None) alanlarını doldurur; dolu alana dokunmaz.

    Döndürür: {'customers_changed': n, 'phone': n, 'email': n, 'notes': n, 'created_at': n}
    overwrite_created_at: YALNIZCA seed'de (yeni eklenen satırlar) True verilir. Sebep: created_at sütununun
        veritabanı varsayılanı (CURRENT_TIMESTAMP) vardır; flush sonrası SQLAlchemy bu alanı 'veritabanı atadı'
        diye işaretler ve okunduğunda bugünün tarihini döndürür, yani None görünmez ve sentetik tarih yazılmazdı.
        Backfill'de ASLA True verilmez: mevcut satırlarda dolu bir tarihin üzerine yazılmamalıdır.
    Not: 'notes' boş olabilen bir alandır. Üretici bir müşteri için 'not yok' kararı verdiyse o alan boş kalır;
    aynı müşteri için tekrar çalıştırıldığında aynı karar çıkar, yani işlem tekrarlanabilirdir (idempotent).
    """
    counts = {"customers_changed": 0, "phone": 0, "email": 0, "notes": 0, "created_at": 0}
    for c in customers:
        if only_ids_up_to is not None and c.customer_id > only_ids_up_to:
            continue
        values = contact_values(c.customer_id, c.first_name, c.last_name, before)
        changed = False
        for field, value in values.items():
            force = field == "created_at" and overwrite_created_at   # getattr'dan ÖNCE: gereksiz yeniden okuma olmasın
            if value is not None and (force or getattr(c, field) is None):
                setattr(c, field, value)
                counts[field] += 1
                changed = True
        counts["customers_changed"] += changed
    return counts
