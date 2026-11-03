import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.utils.translation import gettext as _
from openpyxl import load_workbook

from catalog.models import Part
from warehouse.models import Stock

COLUMN_ALIASES = {
    'sku': {'sku', 'article', 'артикул'},
    'name': {'name', 'назва', 'название'},
    'manufacturer': {'manufacturer', 'brand', 'виробник', 'производитель'},
    'retail_price': {'retail_price', 'price', 'ціна', 'цена', 'роздрібна_ціна', 'розничная_цена'},
    'note': {'note', 'примітка', 'примечание'},
    'is_active': {'is_active', 'active', 'активна', 'активний', 'активен'},
}
REQUIRED_COLUMNS = ('sku', 'name', 'manufacturer', 'retail_price')
UPDATE_FIELDS = ('name', 'manufacturer', 'retail_price', 'note', 'is_active')
TRUE_VALUES = {'1', 'true', 'yes', 'так', 'да', '+'}
FALSE_VALUES = {'0', 'false', 'no', 'ні', 'нет', '-'}
MAX_PRICE = Decimal('9999999999.99')


class ImportFileError(Exception):
    pass


@dataclass
class RowError:
    row: int
    column: str
    message: str


@dataclass
class ImportResult:
    dry_run: bool
    total_rows: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    errors: list = field(default_factory=list)


def normalize_header(value):
    return str(value or '').strip().lower().replace(' ', '_')


def cell_to_text(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_csv(content):
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError as error:
        raise ImportFileError(_('The CSV file must be in UTF-8 encoding.')) from error
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=';,\t')
    except csv.Error:
        dialect = csv.excel
    return list(csv.reader(io.StringIO(text), dialect))


def read_xlsx(content):
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as error:
        raise ImportFileError(_('The XLSX file could not be read.')) from error
    try:
        return [list(row) for row in workbook.active.iter_rows(values_only=True)]
    finally:
        workbook.close()


def read_rows(uploaded_file):
    max_size = settings.PRICE_IMPORT_MAX_SIZE
    if uploaded_file.size > max_size:
        raise ImportFileError(
            _('The file is too large. Maximum size is %(size)d MB.') % {'size': max_size // (1024 * 1024)}
        )
    name = uploaded_file.name.lower()
    content = uploaded_file.read()
    if name.endswith('.csv'):
        table = read_csv(content)
    elif name.endswith('.xlsx'):
        table = read_xlsx(content)
    else:
        raise ImportFileError(_('Unsupported file type. Upload a CSV or XLSX file.'))
    table = [[cell_to_text(value) for value in row] for row in table]
    table = [row for row in table if any(row)]
    if not table:
        raise ImportFileError(_('The file is empty.'))

    columns = {}
    for index, header in enumerate(table[0]):
        normalized = normalize_header(header)
        for column, aliases in COLUMN_ALIASES.items():
            if normalized in aliases and column not in columns:
                columns[column] = index
    missing = [column for column in REQUIRED_COLUMNS if column not in columns]
    if missing:
        raise ImportFileError(_('Required columns are missing: %(columns)s.') % {'columns': ', '.join(missing)})

    rows = table[1:]
    max_rows = settings.PRICE_IMPORT_MAX_ROWS
    if len(rows) > max_rows:
        raise ImportFileError(_('Too many rows. Maximum is %(count)d.') % {'count': max_rows})

    result = []
    for number, row in enumerate(rows, start=2):
        values = {column: row[index] if index < len(row) else '' for column, index in columns.items()}
        result.append((number, values))
    return result


def parse_price(value):
    try:
        price = Decimal(value.replace(' ', '').replace(' ', '').replace(',', '.'))
    except InvalidOperation:
        return None, _('Enter a number.')
    if not price.is_finite():
        return None, _('Enter a number.')
    if price < 0:
        return None, _('The price cannot be negative.')
    if price > MAX_PRICE:
        return None, _('The price is too large.')
    if price != price.quantize(Decimal('0.01')):
        return None, _('Use at most 2 decimal places.')
    return price.quantize(Decimal('0.01')), None


def validate_row(number, values):
    errors = []
    data = {}
    for column in ('sku', 'name', 'manufacturer', 'note'):
        value = values.get(column, '')
        max_length = Part._meta.get_field(column).max_length
        if column != 'note' and not value:
            errors.append(RowError(number, column, _('This field is required.')))
        elif max_length and len(value) > max_length:
            errors.append(
                RowError(number, column, _('Too long: at most %(count)d characters.') % {'count': max_length})
            )
        data[column] = value
    if data['sku'] and not Part.normalize_sku(data['sku']):
        errors.append(RowError(number, 'sku', _('The SKU must contain letters or digits.')))

    price_text = values.get('retail_price', '')
    if not price_text:
        errors.append(RowError(number, 'retail_price', _('This field is required.')))
    else:
        price, message = parse_price(price_text)
        if message:
            errors.append(RowError(number, 'retail_price', message))
        data['retail_price'] = price

    active_text = values.get('is_active', '').lower()
    if not active_text or active_text in TRUE_VALUES:
        data['is_active'] = True
    elif active_text in FALSE_VALUES:
        data['is_active'] = False
    else:
        errors.append(RowError(number, 'is_active', _('Use yes or no.')))
    return data, errors


def find_existing(rows):
    skus = [data['sku'] for _number, data in rows]
    by_sku = {part.sku: part for part in Part.objects.filter(sku__in=skus)}
    missing = {Part.normalize_sku(sku) for sku in skus if sku not in by_sku}
    by_normalized = {}
    for part in Part.objects.filter(sku_normalized__in=missing):
        by_normalized.setdefault(part.sku_normalized, []).append(part)
    existing = {}
    for _number, data in rows:
        part = by_sku.get(data['sku'])
        if part is None:
            candidates = by_normalized.get(Part.normalize_sku(data['sku']), [])
            part = candidates[0] if len(candidates) == 1 else None
        existing[data['sku']] = part
    return existing


def import_prices(uploaded_file, dry_run=False):
    result = ImportResult(dry_run=dry_run)
    rows = read_rows(uploaded_file)
    result.total_rows = len(rows)

    valid_rows = []
    seen = {}
    for number, values in rows:
        data, errors = validate_row(number, values)
        normalized = Part.normalize_sku(data['sku'])
        if not errors and normalized in seen:
            errors.append(
                RowError(number, 'sku', _('Duplicate SKU, already in row %(row)d.') % {'row': seen[normalized]})
            )
        if errors:
            result.errors.extend(errors)
            continue
        seen[normalized] = number
        valid_rows.append((number, data))

    existing = find_existing(valid_rows)
    to_create = []
    to_update = []
    for _number, data in valid_rows:
        part = existing[data['sku']]
        if part is None:
            to_create.append(Part(sku=data['sku'], sku_normalized=Part.normalize_sku(data['sku']), **_fields(data)))
            continue
        changed = False
        for name, value in _fields(data).items():
            if getattr(part, name) != value:
                setattr(part, name, value)
                changed = True
        if changed:
            to_update.append(part)
        else:
            result.unchanged += 1
    result.created = len(to_create)
    result.updated = len(to_update)

    if not dry_run and (to_create or to_update):
        with transaction.atomic():
            created = Part.objects.bulk_create(to_create, batch_size=500)
            Stock.objects.bulk_create([Stock(part=part) for part in created], batch_size=500)
            Part.objects.bulk_update(to_update, UPDATE_FIELDS, batch_size=500)
    return result


def _fields(data):
    return {name: data[name] for name in UPDATE_FIELDS}


def errors_to_csv(errors):
    output = io.StringIO()
    output.write('﻿')
    writer = csv.writer(output, delimiter=';')
    writer.writerow([_('Row'), _('Column'), _('Error')])
    for error in errors:
        writer.writerow([error['row'], error['column'], error['message']])
    return output.getvalue()
