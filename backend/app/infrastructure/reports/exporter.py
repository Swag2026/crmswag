"""Turns a list of dict rows into CSV / Excel / PDF bytes, given a shared
column spec. One place so every report (aging, collection cases, ...) gets
the same export behavior instead of reimplementing formatting per report.

PDF uses reportlab (pure Python) rather than WeasyPrint: WeasyPrint needs
native system libraries (pango/cairo/gdk-pixbuf) that aren't available in
Vercel's Python serverless runtime. Arabic has no native RTL/shaping
support in reportlab, so it's done explicitly: arabic_reshaper joins
letters into their correct positional glyph forms, python-bidi reorders
the text for visual (left-to-right-drawn) display, and a bundled
DejaVuSans font (Arabic-glyph coverage confirmed, MIT/Bitstream-Vera
licensed for embedding) replaces relying on whatever fonts happen to be
installed on the host, which serverless can't guarantee.
"""

import csv
import io
import os
import re
from datetime import date, datetime

import arabic_reshaper
from bidi.algorithm import get_display
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

Column = tuple[str, str]  # (row dict key, header label)

_FONTS_DIR = os.path.join(os.path.dirname(__file__), "fonts")
pdfmetrics.registerFont(TTFont("Body", os.path.join(_FONTS_DIR, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("Body-Bold", os.path.join(_FONTS_DIR, "DejaVuSans-Bold.ttf")))

_ARABIC_RE = re.compile(r"[؀-ۿ]")


def _shape(text: str) -> str:
    """Reshape+reorder only if the string actually contains Arabic —
    numbers and plain Latin text pass through untouched."""
    if not text or not _ARABIC_RE.search(text):
        return text
    return get_display(arabic_reshaper.reshape(text))


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def to_csv(rows: list[dict], columns: list[Column]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([header for _, header in columns])
    for row in rows:
        writer.writerow([_cell(row.get(key)) for key, _ in columns])
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens Arabic UTF-8 correctly


def to_xlsx(rows: list[dict], columns: list[Column], title: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31] or "Report"
    ws.sheet_view.rightToLeft = True

    for col_idx, (_, header) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = Font(bold=True)

    for row_idx, row in enumerate(rows, start=2):
        for col_idx, (key, _) in enumerate(columns, start=1):
            value = row.get(key)
            ws.cell(row=row_idx, column=col_idx, value=value if not isinstance(value, (date, datetime)) else value.isoformat())

    for col_idx, (key, header) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = max(12, len(header) + 4)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(rows: list[dict], columns: list[Column], title: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4), topMargin=16 * mm, bottomMargin=14 * mm, leftMargin=12 * mm, rightMargin=12 * mm
    )

    title_style = ParagraphStyle("title", fontName="Body-Bold", fontSize=16, leading=20, alignment=TA_RIGHT, spaceAfter=6)
    meta_style = ParagraphStyle("meta", fontName="Body", fontSize=9, leading=12, textColor=colors.grey, alignment=TA_RIGHT)
    header_style = ParagraphStyle("header", fontName="Body-Bold", fontSize=9, alignment=TA_RIGHT, textColor=colors.white)
    cell_style = ParagraphStyle("cell", fontName="Body", fontSize=8.5, alignment=TA_RIGHT)

    # Columns are given in logical (RTL) reading order; reversed here because
    # reportlab lays tables out left-to-right with no native RTL flow.
    rtl_columns = list(reversed(columns))
    table_data = [[Paragraph(_shape(header), header_style) for _, header in rtl_columns]]
    for row in rows:
        table_data.append([Paragraph(_shape(_cell(row.get(key))), cell_style) for key, _ in rtl_columns])

    usable_width = landscape(A4)[0] - 24 * mm
    col_width = usable_width / max(len(rtl_columns), 1)
    table = Table(table_data, colWidths=[col_width] * len(rtl_columns), repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2f6f5e")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#999999")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafafa")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )

    meta_text = f"تاريخ التقرير: {date.today().isoformat()} — عدد السجلات: {len(rows)}"
    story = [
        Paragraph(_shape(title), title_style),
        Paragraph(_shape(meta_text), meta_style),
        Spacer(1, 10),
        table,
    ]
    doc.build(story)
    return buf.getvalue()
