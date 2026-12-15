
import json
import os

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from sqlalchemy import text

from web.postgres_db import get_engine
from web.report_archive import require_admin, protect_database


def save_ai_report(user_id, report):

    if report.get("status") not in ("ok", "partial"):
        raise ValueError("Invalid report status.")

    with get_engine().begin() as conn:
        protect_database(conn)
        require_admin(conn, user_id)

        return conn.execute(text("""
            INSERT INTO public.ai_report_history
                (user_id, title, report_status, report_data)
            VALUES
                (:user_id, :title, :status, CAST(:data AS jsonb))
            RETURNING report_id
        """), {
            "user_id": user_id,
            "title": report.get("title") or "AI Raporu",
            "status": report["status"],
            "data": json.dumps(
                report, ensure_ascii=False, default=str
            )
        }).scalar_one()


def list_ai_reports(user_id):

    with get_engine().connect() as conn:
        require_admin(conn, user_id)

        rows = conn.execute(text("""
            SELECT report_id, title, report_status, created_at
            FROM public.ai_report_history
            ORDER BY report_id DESC
            LIMIT 100
        """)).mappings().all()

    return [
        {
            **dict(row),
            "created_at": row["created_at"].isoformat()
        }
        for row in rows
    ]


def get_ai_report(user_id, report_id):

    with get_engine().connect() as conn:
        require_admin(conn, user_id)

        report = conn.execute(text("""
            SELECT report_data
            FROM public.ai_report_history
            WHERE report_id = :id
        """), {"id": report_id}).scalar_one_or_none()

    if report is None:
        raise LookupError("Report not found.")

    report = dict(report)
    report["report_id"] = report_id
    return report


LABELS = {
    "executive_summary": "Y\u00f6netici \u00d6zeti",
    "summary": "\u00d6zet",
    "key_findings": "Temel Bulgular",
    "findings": "Bulgular",
    "recommendations": "\u00d6neriler",
    "limitations": "S\u0131n\u0131rl\u0131l\u0131klar",
    "conclusion": "Sonu\u00e7"
}


def as_text(value):
    if value is None:
        return "-"
    if isinstance(value, list):
        return "\n".join(as_text(v) for v in value)
    if isinstance(value, dict):
        return "\n".join(
            str(k) + ": " + as_text(v)
            for k, v in value.items()
        )
    return str(value)


def section_rows(section):
    data = section.get("result") or section.get("data") or section
    columns = data.get("columns") or section.get("columns") or []
    rows = data.get("rows") or section.get("rows") or []

    return columns, [
        [row.get(c) for c in columns]
        if isinstance(row, dict)
        else list(row)
        for row in rows
    ]


def export_ai_excel(report):

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    wb = Workbook()
    ws = wb.active
    ws.title = "AI Raporu"

    def safe(v):
        if isinstance(v, (int, float, bool)):
            return v
        value = ILLEGAL_CHARACTERS_RE.sub("", as_text(v))
        if value.lstrip().startswith(("=", "+", "-", "@")):
            value = "'" + value
        return value

    def append(sheet, values):
        sheet.append([safe(v) for v in values])

    append(ws, [report.get("title")])
    append(ws, ["Model", "Gemini"])
    append(ws, ["Tarih", report.get("generated_at")])
    append(ws, ["Durum", report.get("status")])
    append(ws, ["Istek", report.get("request")])

    for key, value in (report.get("analysis") or {}).items():
        append(ws, [LABELS.get(key, key), as_text(value)])

    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 100

    for i, section in enumerate(report.get("sections", []), 1):
        sh = wb.create_sheet("Bolum_" + str(i))
        columns, rows = section_rows(section)

        append(sh, [section.get("title", "Rapor")])
        append(sh, columns)

        for row in rows:
            append(sh, row)

        sh.freeze_panes = "A3"

        for column in sh.columns:
            sh.column_dimensions[column[0].column_letter].width = 24

    for sh in wb.worksheets:
        for cell in sh[1]:
            cell.fill = PatternFill("solid", fgColor="245940")
            cell.font = Font(color="FFFFFF", bold=True)

    result = BytesIO()
    wb.save(result)
    return result.getvalue()


def export_ai_pdf(report):

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer,
        LongTable, TableStyle
    )

    fonts = [
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/arial.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    ]

    font = next((f for f in fonts if f.is_file()), None)

    if font is None:
        raise RuntimeError("Turkish compatible PDF font not found.")

    pdfmetrics.registerFont(TTFont("AIReport", str(font)))

    body = ParagraphStyle(
        "body", fontName="AIReport",
        fontSize=10, leading=15
    )

    heading = ParagraphStyle(
        "heading", fontName="AIReport",
        fontSize=15, leading=20,
        textColor=colors.HexColor("#245940")
    )

    def para(value, style=body):
        return Paragraph(
            escape(as_text(value)).replace("\n", "<br/>"),
            style
        )

    story = [
        para(report.get("title", "AI Raporu"), heading),
        Spacer(1, 12),
        para("Gemini | " + str(report.get("generated_at", ""))),
        para("Durum: " + str(report.get("status", ""))),
        Spacer(1, 16)
    ]

    for section in report.get("sections", []):
        story.append(para(section.get("title", "Rapor"), heading))
        story.append(Spacer(1, 8))

        columns, rows = section_rows(section)

        if columns:
            table_data = [[para(c) for c in columns]]

            for row in rows:
                table_data.append([
                    para(row[i] if i < len(row) else "-")
                    for i in range(len(columns))
                ])

            table = LongTable(
                table_data,
                colWidths=[740 / len(columns)] * len(columns),
                repeatRows=1,
                splitInRow=1
            )

            table.setStyle(TableStyle([
                ("BACKGROUND", (0,0), (-1,0),
                 colors.HexColor("#DCE9DF")),
                ("GRID", (0,0), (-1,-1), 0.3,
                 colors.HexColor("#DCE5D7")),
                ("VALIGN", (0,0), (-1,-1), "TOP"),
                ("BOTTOMPADDING", (0,0), (-1,-1), 7),
            ]))

            story.append(table)
            story.append(Spacer(1, 16))

    analysis = report.get("analysis") or {}

    for key, value in analysis.items():
        story.append(para(LABELS.get(key, key), heading))
        story.append(Spacer(1, 5))
        story.append(para(value))
        story.append(Spacer(1, 12))

    result = BytesIO()

    SimpleDocTemplate(
        result,
        pagesize=landscape(A4),
        leftMargin=36,
        rightMargin=36
    ).build(story)

    return result.getvalue()
