"""MCP entegreli Text-to-SQL asistanının ana akışı.

1. MCP üzerinden güncel veritabanı şemasını alır.
2. Dinamik system prompt oluşturur.
3. Gemini ile doğal dildeki sorudan SQL üretir.
4. SQL sorgusunu MCP Server üzerinden çalıştırır.
5. Sonuçları Gemini ile doğal dilde açıklar.

Henüz eklenmeyen özellikler:
- Otomatik SQL hata düzeltme ve yeniden deneme.
- Sohbet hafızası.
"""
import datetime
import json
import re

from . import llm, prompts, sql_tools, mcp_client

def _system_prompt():
    today = datetime.date.today()

    schema_context = sql_tools.get_schema_context()
    data_range = sql_tools.get_data_range()

    return prompts.build_system_prompt(
        today,
        data_range,
        schema_context
    )

def parse_llm_json(text):
    """Modelin JSON yanıtını ayrıştırır. Bozuksa SQL olarak yorumlamayı dener."""
    s = (text or "").strip()
    candidates = [s]  # önce olduğu gibi dene (sql alanının içinde ``` olabilir)
    m = re.search(r"```(?:json)?\s*(.*?)```", s, re.S | re.I)
    if m:
        candidates.append(m.group(1).strip())
    for cand in candidates:
        try:
            data = json.loads(cand)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("action") in ("answer", "refuse", "clarify"):
            return {
                "action": data["action"],
                "sql": (data.get("sql") or "").strip(),
                "message": (data.get("message") or "").strip(),
            }
    # JSON değilse: düz SQL gelmiş olabilir
    sql = sql_tools.clean_sql(text)
    if re.match(r"\s*(select|with)\b", sql, re.I):
        return {"action": "answer", "sql": sql, "message": ""}
    return {"action": "clarify", "sql": "", "message": "Soruyu anlayamadım, biraz daha açık yazar mısınız?"}


def _summarize(question, sql, result):
    rows = result["rows"][:30]
    payload = {
        "soru": question,
        "sql": sql,
        "kolonlar": result["columns"],
        "satirlar": rows,
        "toplam_satir": result["row_count"],
        "kirpildi": result.get("truncated", False),
    }
    text = json.dumps(payload, ensure_ascii=False)
    return llm.generate(prompts.SUMMARY_SYSTEM, [{"role": "user", "text": text}]).strip()



def answer_question(question, history=None, user_id=None, model="gemini"):
    """Seçilen Text-to-SQL modeli ile kullanıcı sorusunu yanıtlar.

    Desteklenen modeller:
        gemini: Google Gemini
        pharmacy_ai: Projeye özel Text-to-SQL modeli
    """

    out = {
        "question": question,
        "model": model,
        "status": "error",
        "sql": "",
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "summary": "",
        "message": "",
        "code": None
    }

    # Model seçiminin doğrulanması
    if model not in ("gemini", "pharmacy_ai"):
        out.update(
            status="error",
            code="INVALID_MODEL",
            message="Geçersiz yapay zekâ modeli seçildi."
        )
        return out

    # PharmacyAI henüz eğitim aşamasında.
    if model == "pharmacy_ai":
        out.update(
            status="error",
            code="MODEL_NOT_READY",
            message="PharmacyAI modeli henüz kullanıma hazır değil."
        )
        return out

    # Gemini Text-to-SQL
    try:
        raw = llm.generate(
            _system_prompt(),
            [{"role": "user", "text": question}],
            json_mode=True
        )

    except llm.LLMError as e:
        out["message"] = f"Yapay zekâ servisine ulaşılamadı: {e}"
        return out

    except mcp_client.MCPClientError:
        out["message"] = "Güncel veritabanı şeması alınamadı."
        return out

    plan = parse_llm_json(raw)

    if plan["action"] == "refuse":
        out.update(
            status="refused",
            message=plan["message"] or "Bu istek yerine getirilemez."
        )
        return out

    if plan["action"] == "clarify":
        out.update(
            status="clarify",
            message=plan["message"]
        )
        return out

    # Ortak SQL yürütme katmanı
    sql = sql_tools.clean_sql(plan["sql"])
    out["sql"] = sql

    result = sql_tools.execute_readonly_sql(
        sql,
        user_id=user_id
    )

    if result["status"] == "rejected":
        out.update(
            status="rejected",
            code=result.get("code"),
            message=result["message"]
        )
        return out

    if result["status"] == "error":
        out.update(
            status="error",
            message=result["message"],
            debug=result.get("debug")
        )
        return out

    out.update(
        status="ok",
        sql=result.get("executed_sql", sql),
        columns=result["columns"],
        rows=result["rows"],
        row_count=result["row_count"],
        truncated=result["truncated"]
    )

    # SQL sonuçlarının doğal dilde açıklanması
    try:
        out["summary"] = _summarize(question, sql, result)

    except llm.LLMError as e:
        out["summary"] = f"(Özet üretilemedi: {e})"

    return out
