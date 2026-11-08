import csv
import datetime
import io
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from django.contrib.admin.utils import label_for_field, lookup_field
from django.utils import formats, timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT_DIR = Path(__file__).resolve().parent / 'fonts'
FONT = 'DejaVuSans'
FONT_BOLD = 'DejaVuSans-Bold'
XLSX_FORMATS = {
    Decimal: '#,##0.00',
    datetime.datetime: 'DD.MM.YYYY HH:MM',
    datetime.date: 'DD.MM.YYYY',
}
XLSX_MAX_COLUMN_WIDTH = 60


class CsvBuffer:
    def write(self, value):
        return value


def get_columns(modeladmin, request):
    names = [name for name in modeladmin.get_list_display(request) if name != 'action_checkbox']
    header = [capfirst(str(label_for_field(name, modeladmin.model, modeladmin))) for name in names]
    return names, header


def clean_value(field, value):
    if field is not None and field.flatchoices:
        return str(dict(field.flatchoices).get(value, value))
    if value is None:
        return ''
    if isinstance(value, bool):
        return str(_('Yes') if value else _('No'))
    if isinstance(value, datetime.datetime):
        return timezone.localtime(value).replace(tzinfo=None) if timezone.is_aware(value) else value
    if isinstance(value, datetime.date | Decimal | int | float):
        return value
    return str(value)


def iter_rows(modeladmin, queryset, names):
    for obj in queryset.iterator(chunk_size=500):
        row = []
        for name in names:
            field, _attr, value = lookup_field(name, obj, modeladmin)
            row.append(clean_value(field, value))
        yield row


def to_text(value):
    if isinstance(value, datetime.datetime):
        return formats.date_format(value, 'SHORT_DATETIME_FORMAT')
    if isinstance(value, datetime.date):
        return formats.date_format(value, 'SHORT_DATE_FORMAT')
    if isinstance(value, Decimal | float):
        return str(value).replace('.', formats.get_format('DECIMAL_SEPARATOR'))
    return str(value)


def build_csv(header, rows):
    writer = csv.writer(CsvBuffer(), delimiter=';')
    yield '﻿'
    yield writer.writerow(header)
    for row in rows:
        yield writer.writerow([to_text(value) for value in row])


def build_xlsx(title, header, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title[:31]
    sheet.append(header)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    widths = [len(str(name)) for name in header]
    for row in rows:
        sheet.append(row)
        for column, value in enumerate(row, start=1):
            number_format = XLSX_FORMATS.get(type(value))
            if number_format:
                sheet.cell(row=sheet.max_row, column=column).number_format = number_format
            widths[column - 1] = max(widths[column - 1], len(to_text(value)))
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = min(width + 2, XLSX_MAX_COLUMN_WIDTH)
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def register_fonts():
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(FONT_DIR / 'DejaVuSans.ttf')))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, str(FONT_DIR / 'DejaVuSans-Bold.ttf')))


def draw_page_number(canvas, document):
    canvas.saveState()
    canvas.setFont(FONT, 8)
    canvas.drawRightString(document.pagesize[0] - document.rightMargin, 6 * mm, str(canvas.getPageNumber()))
    canvas.restoreState()


def build_pdf(title, header, rows):
    register_fonts()
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=title,
    )
    cell_style = ParagraphStyle('cell', fontName=FONT, fontSize=8, leading=10)
    head_style = ParagraphStyle('head', parent=cell_style, fontName=FONT_BOLD)
    title_style = ParagraphStyle('title', fontName=FONT_BOLD, fontSize=14, leading=18)
    data = [[Paragraph(escape(str(name)), head_style) for name in header]]
    for row in rows:
        data.append([Paragraph(escape(to_text(value)), cell_style) for value in row])
    column_count = max(len(header), 1)
    table = Table(data, colWidths=[document.width / column_count] * column_count, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e9ecef')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8f9fa')]),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ]
        )
    )
    generated = formats.date_format(timezone.localtime(), 'SHORT_DATETIME_FORMAT')
    story = [
        Paragraph(escape(title), title_style),
        Paragraph(escape(generated), cell_style),
        Spacer(1, 4 * mm),
        table,
    ]
    document.build(story, onFirstPage=draw_page_number, onLaterPages=draw_page_number)
    return buffer.getvalue()
