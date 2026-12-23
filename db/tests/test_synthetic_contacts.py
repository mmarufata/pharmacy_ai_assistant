"""Sentetik müşteri iletişim verisi testleri (veritabanı gerektirmez)."""
import re
from datetime import date
from types import SimpleNamespace

import pytest

from app.db import synthetic_contacts as sc

# web/app.py ile BİREBİR aynı doğrulama kuralları
PHONE_RE = re.compile(r"05[0-9]{9}")
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
BEFORE = date(2026, 6, 1)


def customer(cid=1, first="Ayşe", last="Yılmaz", **fields):
    base = dict(customer_id=cid, first_name=first, last_name=last, phone=None, email=None, notes=None, created_at=None)
    base.update(fields)
    return SimpleNamespace(**base)


def test_phone_matches_web_rule_and_is_unique():
    phones = [sc.synthetic_phone(i) for i in range(1, 5001)]
    assert all(PHONE_RE.fullmatch(p) and len(p) == 11 for p in phones)
    assert len(set(phones)) == len(phones)


@pytest.mark.parametrize("bad_id", [0, -1, 10_000_000])
def test_phone_rejects_out_of_range_ids(bad_id):
    with pytest.raises(ValueError):
        sc.synthetic_phone(bad_id)


def test_email_matches_web_rule_ascii_and_reserved_domain():
    for i in range(1, 500):
        e = sc.synthetic_email("Şükrü", "Çelik", i)
        assert EMAIL_RE.fullmatch(e) and len(e) <= 254
        assert e.isascii() and e == e.lower()
        assert e.endswith("@example.com")  # gerçek bir alan adı olamaz


def test_turkish_characters_are_transliterated():
    assert sc.synthetic_email("Şükrü", "Çelik", 7) == "sukru.celik.7@example.com"
    assert sc.synthetic_email("İbrahim", "Doğan", 8) == "ibrahim.dogan.8@example.com"
    assert sc.synthetic_email("Ayşe", "Öztürk", 9) == "ayse.ozturk.9@example.com"


def test_same_name_different_customers_get_different_emails():
    assert sc.synthetic_email("Ali", "Kaya", 1) != sc.synthetic_email("Ali", "Kaya", 2)


def test_weird_names_still_produce_valid_email():
    e = sc.synthetic_email("  ", "'-.", 3)
    assert EMAIL_RE.fullmatch(e) and e.isascii()


def test_values_are_deterministic_per_customer():
    a = sc.contact_values(5, "Ali", "Kaya", BEFORE)
    assert a == sc.contact_values(5, "Ali", "Kaya", BEFORE)
    assert a != sc.contact_values(6, "Ali", "Kaya", BEFORE)


def test_created_at_is_before_given_date_within_a_year():
    for i in range(1, 300):
        v = sc.contact_values(i, "Ali", "Kaya", BEFORE)["created_at"]
        assert v.date() < BEFORE and (BEFORE - v.date()).days <= 365


def test_notes_are_short_known_texts_with_reasonable_fill_rate():
    notes = [sc.contact_values(i, "Ali", "Kaya", BEFORE)["notes"] for i in range(1, 2001)]
    filled = [n for n in notes if n is not None]
    assert all(n in sc.NOTES and len(n) <= 500 for n in filled)
    assert 0.15 < len(filled) / len(notes) < 0.35  # ayar: NOTE_FILL_RATE = 0.25


def test_fill_only_touches_empty_fields():
    c = customer(phone="05321234567", email="gercek@ornek.com")
    counts = sc.fill_customer_contacts([c], before=BEFORE)
    assert c.phone == "05321234567" and c.email == "gercek@ornek.com"   # dolu alan korundu
    assert c.created_at is not None
    assert counts["phone"] == 0 and counts["email"] == 0 and counts["created_at"] == 1


def test_fill_is_idempotent():
    cs = [customer(i) for i in range(1, 200)]
    first = sc.fill_customer_contacts(cs, before=BEFORE)
    snapshot = [(c.phone, c.email, c.notes, c.created_at) for c in cs]
    second = sc.fill_customer_contacts(cs, before=BEFORE)
    assert first["customers_changed"] == 199 and first["phone"] == 199
    assert second["customers_changed"] == 0
    assert snapshot == [(c.phone, c.email, c.notes, c.created_at) for c in cs]


def test_only_ids_up_to_limits_scope():
    cs = [customer(i) for i in (1, 2, 300, 301)]
    sc.fill_customer_contacts(cs, before=BEFORE, only_ids_up_to=300)
    assert [c.phone is not None for c in cs] == [True, True, True, False]


def test_seed_and_backfill_produce_identical_values_for_same_customer():
    # seed yolu ve backfill yolu aynı fonksiyonu kullanır: aynı müşteri -> aynı değer
    a, b = customer(42), customer(42)
    sc.fill_customer_contacts([a], before=BEFORE)
    sc.fill_customer_contacts([b], before=BEFORE)
    assert (a.phone, a.email, a.notes, a.created_at) == (b.phone, b.email, b.notes, b.created_at)


def test_overwrite_created_at_only_when_explicitly_requested():
    from datetime import datetime
    existing = datetime(2020, 1, 1, 12, 0, 0)
    kept, replaced = customer(1, created_at=existing), customer(1, created_at=existing)
    sc.fill_customer_contacts([kept], before=BEFORE)                              # backfill davranışı
    sc.fill_customer_contacts([replaced], before=BEFORE, overwrite_created_at=True)  # seed davranışı
    assert kept.created_at == existing                  # dolu tarih korunur
    assert replaced.created_at != existing and replaced.created_at.date() < BEFORE
