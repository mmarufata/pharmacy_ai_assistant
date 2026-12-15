"""SQL temizleme ve `execute_readonly_sql` STUB'ı.

Stub, MCP sunucusundaki `execute_readonly_sql` aracının DÖNÜŞ SÖZLEŞMESİNİ taklit eder
(README 6.3): {"status": "ok" | "rejected" | "error", ...}. MCP'ye geçince yalnızca
`execute_readonly_sql` fonksiyonunun gövdesi gerçek MCP çağrısıyla değiştirilir.

NOT: Buradaki ön kontroller yalnızca yerel geliştirme içindir. Asıl güvenlik (salt okunur rol,
AST doğrulaması, tablo/kolon izinleri) Meral'in MCP sunucusundadır; bu stub onun yerine geçmez.
"""
import datetime
import decimal
import re
import time
from . import mcp_client

from . import config

MAX_ROWS = 500
TIMEOUT_MS = 5000

# Gerçek sistemde yapay zekâya kapalı olan tablolar (yerel veritabanında zaten yoktur,
# ama MCP'nin vereceği `rejected` cevabını taklit etmek için burada da reddediyoruz).
_BLOCKED_TABLES = {
    "users", "customers", "audit_logs", "roles", "login_history", "password_resets",
}
_FORBIDDEN_WORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|merge|call|"
    r"execute|vacuum|set|explain)\b",
    re.I,
)


def clean_sql(text):
    """Model çıktısındaki ```sql ... ``` bloğunu ve sondaki ';' işaretini temizler."""
    s = (text or "").strip()
    m = re.search(r"```(?:sql|postgresql|pgsql)?\s*(.*?)```", s, re.S | re.I)
    if m:
        s = m.group(1).strip()
    s = s.strip()
    while s.endswith(";"):
        s = s[:-1].rstrip()
    return s


def _strip_literals_and_comments(sql):
    s = re.sub(r"--[^\n]*", " ", sql)
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
    s = re.sub(r"'(?:[^']|'')*'", "''", s)
    return s


def precheck(sql):
    """Yerel ön kontrol. Geçerse None, geçmezse MCP biçiminde `rejected` sözlüğü döner."""
    if not sql.strip():
        return _rej("EMPTY", "Sorgu boş.")
    if len(sql) > 4000:
        return _rej("TOO_LONG", "Sorgu çok uzun.")
    s = _strip_literals_and_comments(sql)
    if ";" in s:
        return _rej("MULTIPLE_STATEMENTS", "Yalnızca tek bir sorgu çalıştırılabilir.")
    if not re.match(r"\s*(select|with)\b", s, re.I):
        return _rej("NOT_SELECT", "Yalnızca SELECT sorguları çalıştırılabilir.")
    if _FORBIDDEN_WORDS.search(s):
        return _rej("FORBIDDEN_STATEMENT", "Bu işlem yapılamaz. Yalnızca okuma yapılabilir.")
    if re.search(r"\b(pg_\w+|information_schema|current_setting|version)\b", s, re.I):
        return _rej("FORBIDDEN_FUNCTION", "Sorgu izin verilmeyen bir fonksiyon veya şema kullanıyor.")
    for name in re.findall(r"\b(?:from|join)\s+([a-zA-Z_][\w\.]*)", s, re.I):
        parts = name.lower().split(".")
        if len(parts) > 1 and parts[0] != "ai":
            return _rej("TABLE_NOT_ALLOWED", "Sorgu erişime izin verilmeyen bir tabloya başvuruyor.")
        if parts[-1] in _BLOCKED_TABLES:
            return _rej("TABLE_NOT_ALLOWED", "Sorgu erişime izin verilmeyen bir tabloya başvuruyor.")
    return None


def _rej(code, message):
    return {"status": "rejected", "code": code, "message": message}


def _json_value(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat()
    return v


def _connect():
    import psycopg2  # geç içe aktarma: testlerde psycopg2 olmadan da çalışsın

    return psycopg2.connect(config.DATABASE_URL)



def execute_readonly_sql(
    sql: str,
    user_id: int | None = None
) -> dict:
    """SQL sorgusunu MCP Server üzerinden çalıştırır."""

    sql = clean_sql(sql)

    try:
        return mcp_client.execute_readonly_sql(
            sql=sql,
            user_id=user_id
        )

    except mcp_client.MCPClientError:
        return {
            "status": "error",
            "message": "MCP Server ile iletişim kurulamadı."
        }



def get_data_range():
    """Satış tarih aralığını MCP Server üzerinden alır."""

    try:
        result = mcp_client.get_database_statistics()

        if result.get("status") != "ok":
            return None

        date_range = result.get("sales_date_range", {})

        first = date_range.get("first")
        last = date_range.get("last")

        if not first or not last:
            return None

        return first[:10], last[:10]

    except mcp_client.MCPClientError:
        return None

def get_schema_context() -> str:
    """Güncel MCP şemasını LLM için okunabilir metne dönüştürür."""

    result = mcp_client.get_database_schema()

    if result.get("status") != "ok":
        raise mcp_client.MCPClientError(
            "Güncel veritabanı şeması alınamadı."
        )

    tables = result.get("tables", [])

    if not tables:
        raise mcp_client.MCPClientError(
            "Veritabanı şeması boş döndü."
        )

    lines = [
        "GÜNCEL VERİTABANI ŞEMASI",
        f"SQL Dialect: {result.get('dialect', 'postgresql')}",
        "",
        "GENEL KURALLAR:"
    ]

    for note in result.get("notes", []):
        lines.append(f"- {note}")

    for table in tables:
        lines.append("")
        lines.append(f"VIEW: {table['name']}")
        lines.append(
            f"Açıklama: {table.get('description', '')}"
        )

        for column in table.get("columns", []):
            name = column["name"]
            data_type = column["type"]
            description = column.get("description", "")

            lines.append(
                f"  - {name} ({data_type}): {description}"
            )

    return "\n".join(lines)
