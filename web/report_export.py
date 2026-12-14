
from io import BytesIO
from pathlib import Path
from decimal import Decimal
from xml.sax.saxutils import escape
import os

from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer,
    Table, TableStyle
)
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment
)
from openpyxl.utils import get_column_letter


GREEN = "#254D3B"
GRAY = "#64748B"
LIGHT = "#F1F5F9"


def tr(value):

    return str(value).translate(str.maketrans({
        "i": "i"
    }))


def money(value):

    return (
        f"{Decimal(str(value)):,.2f}"
        .replace(",", "_")
        .replace(".", ",")
        .replace("_", ".")
        + " TL"
    )


def register_fonts():

    windows = Path(
        os.environ.get("WINDIR", r"C:\Windows")
    ) / "Fonts"

    candidates = [
        (
            windows / "arial.ttf",
            windows / "arialbd.ttf"
        ),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
        )
    ]

    for regular, bold in candidates:

        if regular.exists() and bold.exists():

            pdfmetrics.registerFont(
                TTFont("ReportRegular", str(regular))
            )

            pdfmetrics.registerFont(
                TTFont("ReportBold", str(bold))
            )

            return

    raise RuntimeError(
        "Turkish-compatible PDF font not found."
    )


def report_sections(report):

    sales = report["sales"]
    stock = report["stock"]
    expiry = report["expiry"]
    rx = report["prescriptions"]
    finance = report["prescription_finances"]

    payment_names = {
        "cash": "Nakit",
        "credit_card": "Kredi Kart\u0131",
        "other": "Di\u011fer",
        "unknown": "Bilinmiyor"
    }

    role_names = {
        "admin": "Y\u00f6netici",
        "pharmacist": "Eczac\u0131",
        "staff": "Kalfa / Personel"
    }

    return [

        (
            "Sat\u0131\u015f \u00d6zeti",
            ["G\u00f6sterge", "De\u011fer"],
            [
                ["Toplam kay\u0131t", sales["total_records"]],
                ["Tamamlanan sat\u0131\u015f", sales["completed_sales"]],
                ["\u0130ptal", sales["cancelled_sales"]],
                ["\u0130ade", sales["refunded_sales"]],
                ["Ciro (TL)", Decimal(sales["revenue"])],
                ["Ortalama sat\u0131\u015f (TL)", Decimal(sales["average_sale"])],
                ["Sat\u0131lan adet", sales["total_quantity"]]
            ],
            set()
        ),

        (
            "\u00d6deme Y\u00f6ntemleri",
            ["Y\u00f6ntem", "Sat\u0131\u015f", "Tutar (TL)"],
            [
                [
                    payment_names.get(
                        row["payment_method"],
                        row["payment_method"]
                    ),
                    row["sale_count"],
                    Decimal(row["amount"])
                ]
                for row in report["payments"]
            ],
            {3}
        ),

        (
            "G\u00fcnl\u00fck Sat\u0131\u015flar",
            ["Tarih", "Sat\u0131\u015f", "Ciro (TL)"],
            [
                [
                    row["sale_day"],
                    row["sale_count"],
                    Decimal(row["revenue"])
                ]
                for row in report["daily_sales"]
            ],
            {3}
        ),

        (
            "En \u00c7ok Sat\u0131lan \u00dcr\u00fcnler",
            ["\u00dcr\u00fcn", "Adet", "Ciro (TL)"],
            [
                [
                    row["product_name"],
                    row["quantity"],
                    Decimal(row["revenue"])
                ]
                for row in report["top_products"]
            ],
            {3}
        ),

        (
            "Stok \u00d6zeti",
            ["G\u00f6sterge", "De\u011fer"],
            [
                ["\u00dcr\u00fcn \u00e7e\u015fidi", stock["total_products"]],
                ["Toplam adet", stock["total_quantity"]],
                ["Stokta olmayan", stock["out_of_stock"]],
                ["Kritik stok", stock["critical_stock"]],
                ["Azalan stok", stock["low_stock"]],
                ["Normal stok", stock["normal_stock"]],
                ["Envanter de\u011feri (TL)", Decimal(stock["inventory_value"])]
            ],
            set()
        ),

        (
            "Stok Uyar\u0131lar\u0131",
            ["\u00dcr\u00fcn", "Stok", "Minimum", "Kategori"],
            [
                [
                    row["product_name"],
                    row["stock_quantity"],
                    row["min_stock_level"],
                    row["category"]
                ]
                for row in report["stock_alerts"]
            ],
            set()
        ),

        (
            "SKT \u00d6zeti",
            ["G\u00f6sterge", "\u00dcr\u00fcn say\u0131s\u0131"],
            [
                ["Tarihi ge\u00e7mi\u015f", expiry["expired"]],
                ["Tarihi yakla\u015fan", expiry["expiring_soon"]],
                ["G\u00fcvenli", expiry["safe"]],
                ["SKT bilinmiyor", expiry["unknown"]]
            ],
            set()
        ),

        (
            "SKT Uyar\u0131lar\u0131",
            ["\u00dcr\u00fcn", "Stok", "Son kullanma tarihi"],
            [
                [
                    row["product_name"],
                    row["stock_quantity"],
                    row["expiry_date"]
                ]
                for row in report["expiry_alerts"]
            ],
            set()
        ),

        (
            "Re\u00e7ete \u00d6zeti",
            ["G\u00f6sterge", "De\u011fer"],
            [
                ["Toplam re\u00e7ete", rx["total_prescriptions"]],
                ["Tamamlanan", rx["completed"]],
                ["Bekleyen", rx["pending"]],
                ["\u0130ptal edilen", rx["cancelled"]],
                ["SGK kapsam\u0131", rx["sgk_covered"]],
                ["\u00d6zel", rx["private"]]
            ],
            set()
        ),

        (
            "SGK Sim\u00fclasyonu",
            ["G\u00f6sterge", "Tutar (TL)"],
            [
                ["\u0130la\u00e7 de\u011feri", Decimal(finance["medicine_value"])],
                ["SGK tutar\u0131", Decimal(finance["sgk_covered_amount"])],
                ["Hasta kat\u0131l\u0131m pay\u0131", Decimal(finance["patient_copay"])],
                ["Fiyat fark\u0131", Decimal(finance["price_difference"])]
            ],
            {2}
        ),

        (
            "Personel Raporu",
            [
                "Personel", "Rol", "Sat\u0131\u015f",
                "Ciro (TL)", "Re\u00e7ete",
                "Tamamlanan", "Bekleyen", "\u0130ptal"
            ],
            [
                [
                    row["user_name"],
                    role_names.get(row["role"], row["role"]),
                    row["sale_count"],
                    Decimal(row["revenue"]),
                    row["prescription_count"],
                    row["completed_prescriptions"],
                    row["pending_prescriptions"],
                    row["cancelled_prescriptions"]
                ]
                for row in report["personnel"]
            ],
            {4}
        )
    ]


def metadata(report):

    return [
        "Rapor d\u00f6nemi: "
        + report["start_date"]
        + " - "
        + report["end_date"],

        "Stok ve SKT g\u00f6r\u00fcnt\u00fcs\u00fc: "
        + report["snapshot_date"],

        "SKT uyar\u0131 s\u00fcresi: "
        + str(report["expiry_days"])
        + " g\u00fcn",

        "SGK tutarlar\u0131 sim\u00fclasyondur; "
        "ger\u00e7ek tahsilat de\u011fildir.",

        "Personel re\u00e7eteleri olu\u015fturan "
        "kullan\u0131c\u0131ya g\u00f6re hesaplan\u0131r."
    ]


def build_pdf(report):

    register_fonts()

    output = BytesIO()

    doc = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=32,
        rightMargin=32,
        topMargin=32,
        bottomMargin=36,
        title="EczaneAI Raporu"
    )

    title_style = ParagraphStyle(
        "ReportTitle",
        fontName="ReportBold",
        fontSize=23,
        leading=29,
        textColor=colors.HexColor(GREEN),
        spaceAfter=14
    )

    heading_style = ParagraphStyle(
        "ReportHeading",
        fontName="ReportBold",
        fontSize=14,
        leading=19,
        textColor=colors.HexColor(GREEN),
        spaceBefore=14,
        spaceAfter=8,
        keepWithNext=True
    )

    body_style = ParagraphStyle(
        "ReportBody",
        fontName="ReportRegular",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#334155")
    )

    header_style = ParagraphStyle(
        "ReportHeader",
        parent=body_style,
        fontName="ReportBold",
        textColor=colors.white
    )

    story = [
        Paragraph(
            "EczaneAI | Y\u00f6netim Raporu",
            title_style
        )
    ]

    for line in metadata(report):

        story.append(
            Paragraph(escape(line), body_style)
        )

    story.append(Spacer(1, 12))

    for title, headers, rows, currency_cols in report_sections(report):

        story.append(
            Paragraph(escape(title), heading_style)
        )

        data = [[
            Paragraph(escape(str(item)), header_style)
            for item in headers
        ]]

        for row in rows:

            cells = []

            for value in row:

                if isinstance(value, Decimal):
                    value = money(value)

                cells.append(
                    Paragraph(
                        escape(str(value if value is not None else "-")),
                        body_style
                    )
                )

            data.append(cells)

        if not rows:

            data.append([
                Paragraph("Kay\u0131t bulunamad\u0131.", body_style)
            ] + [""] * (len(headers) - 1))

        if len(headers) == 8:
            weights = [2.2, 1.5, 1, 1.5, 1, 1.2, 1, 1]

        elif len(headers) >= 3:
            weights = [2.5] + [1] * (len(headers) - 1)

        else:
            weights = [2, 1]

        widths = [
            doc.width * weight / sum(weights)
            for weight in weights
        ]

        table = Table(
            data,
            colWidths=widths,
            repeatRows=1,
            hAlign="LEFT"
        )

        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(GREEN)),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor(LIGHT)]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LINEBELOW", (0, 0), (-1, -1),
             0.25, colors.HexColor("#E2E8F0"))
        ]))

        story.append(table)
        story.append(Spacer(1, 10))

    def footer(canvas, document):

        canvas.saveState()

        canvas.setFont("ReportRegular", 8)
        canvas.setFillColor(colors.HexColor(GRAY))

        canvas.drawString(
            32, 18,
            "EczaneAI | Kurumsal Raporlama"
        )

        canvas.drawRightString(
            landscape(A4)[0] - 32,
            18,
            "Sayfa " + str(document.page)
        )

        canvas.restoreState()

    doc.build(
        story,
        onFirstPage=footer,
        onLaterPages=footer
    )

    return output.getvalue()


def build_excel(report):

    workbook = Workbook()

    overview = workbook.active
    overview.title = "Rapor Bilgileri"

    overview.append(["EczaneAI Y\u00f6netim Raporu"])

    for line in metadata(report):
        overview.append([line])

    overview.column_dimensions["A"].width = 100

    overview["A1"].font = Font(
        bold=True,
        color="FFFFFF",
        size=14
    )

    overview["A1"].fill = PatternFill(
        "solid", fgColor="254D3B"
    )

    for title, headers, rows, currency_cols in report_sections(report):

        sheet = workbook.create_sheet(title[:31])

        sheet.append(headers)

        for row in rows:

            converted = [
                float(value.quantize(Decimal("0.01")))
                if isinstance(value, Decimal)
                else value
                for value in row
            ]

            sheet.append(converted)

            for cell in sheet[sheet.max_row]:

                if isinstance(cell.value, str):
                    cell.data_type = "s"

        for cell in sheet[1]:

            cell.font = Font(
                bold=True,
                color="FFFFFF"
            )

            cell.fill = PatternFill(
                "solid", fgColor="254D3B"
            )

            cell.alignment = Alignment(
                vertical="center",
                wrap_text=True
            )

        sheet.row_dimensions[1].height = 28
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

        for row in sheet.iter_rows(min_row=2):

            for cell in row:

                cell.alignment = Alignment(
                    vertical="center",
                    wrap_text=True
                )

                if cell.row % 2 == 0:

                    cell.fill = PatternFill(
                        "solid", fgColor="F1F5F9"
                    )

                if cell.column in currency_cols or isinstance(
                    cell.value, float
                ):
                    cell.number_format = '#,##0.00'

        for column in sheet.columns:

            max_length = max(
                len(str(cell.value or ""))
                for cell in column
            )

            sheet.column_dimensions[
                get_column_letter(column[0].column)
            ].width = min(48, max(14, max_length + 4))

    output = BytesIO()
    workbook.save(output)

    return output.getvalue()
