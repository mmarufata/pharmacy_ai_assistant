
"""Gemini ile dinamik rapor planı oluşturur."""

import json
import datetime

from .. import llm, sql_tools


REPORT_PLANNER_SYSTEM = """
Sen bir eczane yönetim sisteminin AI rapor planlayıcısısın.

Kullanıcının Türkçe rapor isteğini analiz et.
Gerekli analizleri ve PostgreSQL SELECT sorgularını belirle.

KURALLAR:
- Yalnızca verilen veritabanı şemasını kullan.
- Her bölüm için tek bir SELECT sorgusu üret.
- Tablo adlarına şema öneki ekleme.
- En fazla 5 analiz bölümü oluştur.
- Veritabanında olmayan kolon veya tablo uydurma.
- Sayısal sonuç uydurma.
- Satış analizlerinde varsayılan olarak completed satışları kullan.
- Ödeme tutarı sales.total_amount alanından alınır.
- Güncel stok ve SKT analizlerinde is_active = TRUE kullan.
- Kritik stok: stock_quantity <= min_stock_level.
- Geçmiş satışlarda pasif ürünleri dışlama.
- JOIN ilişkilerini doğru kullan.
- Alış maliyeti bulunmadığından net kâr hesaplama.
- Reçete ve satış tutarlarını birleştirme.
- SGK tutarlarının sentetik simülasyon olduğunu belirt.
- Müşteri, hasta, personel ve kullanıcı verilerini isteme.
- Veri değiştiren veya silen sorgular üretme.
- Tarih belirtilmemiş satış ve reçete raporlarında
  bugün dahil son 30 takvim gününü kullan.
- Güncel stok analizlerinde mevcut stok görüntüsünü kullan.
- Şema ile cevaplanamayan isteklerde refuse döndür.
- Belirsiz rapor isteklerinde clarify döndür.
- Grafik türünü sorgunun sonucuna uygun seç.
- Tek değerli özetler için none kullan.
- Grafik türleri: bar, line, pie, none.
- Son N takvim günü için başlangıç tarihi bugün - (N-1) gündür.
- Tarih aralıklarında hem başlangıç hem bitiş sınırını kullan.
- Timestamp kolonlarında bitiş tarihinin ertesi gününü
  hariç tutarak filtrele.
- Satış raporlarında toplam ciro ve tamamlanan satış
  sayısını içeren bir özet bölümü oluştur.
- Planlama aşamasında raporun tamamlandığını iddia etme.
- Başarılı planlarda message alanını boş bırak.

Yalnızca geçerli JSON döndür.

JSON FORMATI:
{
    "action": "answer",
    "title": "Rapor başlığı",
    "sections": [
        {
            "title": "Bölüm başlığı",
            "sql": "SELECT ...",
            "chart_type": "bar"
        }
    ],
    "message": ""
}

Refuse veya clarify durumunda sections boş olmalı
ve message alanında Türkçe açıklama bulunmalıdır.
"""


class ReportPlanningError(RuntimeError):
    """Rapor planı oluşturulamadığında kullanılır."""


def create_report_plan(request_text: str) -> dict:

    schema_context = sql_tools.get_schema_context()
    data_range = sql_tools.get_data_range()

    system_prompt = (
        REPORT_PLANNER_SYSTEM
        + "\n\n"
        + schema_context
        + f"\n\nBugünün tarihi: {datetime.date.today()}"
        + f"\nSatış verisi tarih aralığı: {data_range}"
    )

    raw = llm.generate(
        system_prompt,
        [{"role": "user", "text": request_text}],
        json_mode=True
    )

    try:
        plan = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ReportPlanningError(
            "Gemini geçerli bir rapor planı oluşturamadı."
        ) from exc

    if not isinstance(plan, dict):
        raise ReportPlanningError("Geçersiz rapor formatı.")

    action = plan.get("action")

    if action not in ("answer", "refuse", "clarify"):
        raise ReportPlanningError("Geçersiz rapor işlemi.")

    if action != "answer":
        return {
            "action": action,
            "title": "",
            "sections": [],
            "message": str(plan.get("message") or "")
        }

    sections = plan.get("sections")

    if not isinstance(sections, list) or not 1 <= len(sections) <= 5:
        raise ReportPlanningError(
            "Rapor 1 ile 5 analiz bölümü içermelidir."
        )

    for section in sections:

        if not isinstance(section, dict):
            raise ReportPlanningError("Geçersiz rapor bölümü.")

        for field in ("title", "sql"):
            value = section.get(field)

            if not isinstance(value, str) or not value.strip():
                raise ReportPlanningError(
                    f"Geçersiz bölüm alanı: {field}"
                )

        if section.get("chart_type") not in (
            "bar", "line", "pie", "none"
        ):
            section["chart_type"] = "none"

    return plan
