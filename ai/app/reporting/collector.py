
"""Rapor planındaki SQL sorgularını MCP üzerinden çalıştırır."""

from .. import sql_tools


def collect_report_data(
    plan: dict,
    user_id: int | None = None
) -> dict:

    collected_sections = []
    successful_sections = 0

    for section in plan["sections"]:

        sql = sql_tools.clean_sql(section["sql"])

        result = sql_tools.execute_readonly_sql(
            sql=sql,
            user_id=user_id
        )

        collected = {
            "title": section["title"],
            "chart_type": section["chart_type"],
            "sql": result.get("executed_sql", sql),
            "status": result.get("status", "error"),
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
            "message": ""
        }

        if result.get("status") == "ok":

            collected.update({
                "columns": result["columns"],
                "rows": result["rows"],
                "row_count": result["row_count"],
                "truncated": result.get("truncated", False)
            })

            successful_sections += 1

        else:

            collected["message"] = result.get(
                "message",
                "Rapor bölümü oluşturulamadı."
            )

        collected_sections.append(collected)

    total_sections = len(collected_sections)

    if successful_sections == 0:
        status = "error"

    elif successful_sections < total_sections:
        status = "partial"

    else:
        status = "ok"

    return {
        "status": status,
        "title": plan["title"],
        "sections": collected_sections,
        "total_sections": total_sections,
        "successful_sections": successful_sections
    }
