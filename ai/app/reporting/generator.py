
"""AI raporlama sürecini koordine eder."""

from datetime import datetime
from time import perf_counter

from .. import llm, mcp_client

from .planner import (
    create_report_plan,
    ReportPlanningError
)

from .collector import collect_report_data

from .writer import (
    write_report,
    ReportWritingError
)


def generate_report(
    request_text: str,
    user_id: int | None = None
) -> dict:

    started = perf_counter()

    output = {
        "status": "error",
        "request": request_text,
        "title": "",
        "generated_at": datetime.now().isoformat(
            timespec="seconds"
        ),
        "sections": [],
        "analysis": None,
        "total_sections": 0,
        "successful_sections": 0,
        "message": "",
        "duration_ms": 0
    }

    try:

        if (
            not isinstance(request_text, str)
            or not request_text.strip()
        ):
            output["status"] = "clarify"
            output["message"] = (
                "Lütfen oluşturmak istediğiniz raporu belirtin."
            )
            return output

        # 1. Rapor planlama

        plan = create_report_plan(request_text)

        if plan["action"] != "answer":

            output["status"] = (
                "refused"
                if plan["action"] == "refuse"
                else "clarify"
            )

            output["message"] = plan["message"]

            return output

        output["title"] = plan["title"]

        # 2. Veri toplama

        collected = collect_report_data(
            plan,
            user_id=user_id
        )

        output.update({
            "status": collected["status"],
            "sections": collected["sections"],
            "total_sections": collected["total_sections"],
            "successful_sections": collected[
                "successful_sections"
            ]
        })

        if collected["status"] == "error":

            output["message"] = (
                "Rapor için gerekli veriler alınamadı."
            )

            return output

        # 3. AI rapor yorumlama

        try:

            output["analysis"] = write_report(
                request_text,
                collected
            )

        except (llm.LLMError, ReportWritingError):

            output["status"] = "partial"

            output["message"] = (
                "Rapor verileri alındı ancak "
                "AI değerlendirmesi oluşturulamadı."
            )

            return output

        if output["status"] == "partial":

            output["message"] = (
                "Bazı rapor bölümleri oluşturulamadı."
            )

        return output

    except ReportPlanningError:

        output["message"] = (
            "Geçerli bir rapor planı oluşturulamadı."
        )

        return output

    except mcp_client.MCPClientError:

        output["message"] = (
            "MCP Server ile iletişim kurulamadı."
        )

        return output

    except llm.LLMError:

        output["message"] = (
            "Gemini ile iletişim kurulamadı."
        )

        return output

    finally:

        output["duration_ms"] = round(
            (perf_counter() - started) * 1000
        )
