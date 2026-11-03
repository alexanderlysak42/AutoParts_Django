import io
import time
from decimal import Decimal

import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook

from accounts import roles
from accounts.models import User
from accounts.services import sync_roles, sync_staff_flag
from catalog.models import Part
from catalog.services.price_import import ImportFileError, import_prices
from warehouse.models import Stock

pytestmark = pytest.mark.django_db

HEADER = 'sku;name;manufacturer;retail_price;note;is_active'


def csv_file(lines, name='prices.csv', bom=False):
    content = '\n'.join(lines).encode('utf-8')
    if bom:
        content = b'\xef\xbb\xbf' + content
    return SimpleUploadedFile(name, content, content_type='text/csv')


def xlsx_file(rows):
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile('prices.xlsx', buffer.getvalue())


def test_csv_with_semicolon_creates_parts_and_stock():
    result = import_prices(csv_file([HEADER, 'OC-90;Oil filter;MAHLE;245,50;;yes', 'BP1;Brake pads;Brembo;900;Front;']))

    assert (result.created, result.updated, result.errors) == (2, 0, [])
    part = Part.objects.get(sku='OC-90')
    assert part.sku_normalized == 'OC90'
    assert part.retail_price == Decimal('245.50')
    assert Stock.objects.filter(part=part, quantity=0).exists()
    assert Part.objects.get(sku='BP1').note == 'Front'


def test_csv_with_comma_and_bom():
    result = import_prices(csv_file(['sku,name,manufacturer,price', 'A1,Filter,Bosch,10.5'], bom=True))

    assert result.created == 1
    assert Part.objects.get().retail_price == Decimal('10.50')


def test_ukrainian_headers():
    result = import_prices(csv_file(['Артикул;Назва;Виробник;Ціна', 'A1;Фільтр;Bosch;10']))

    assert result.created == 1


def test_xlsx():
    rows = [['SKU', 'Name', 'Manufacturer', 'Retail price'], [12345, 'Filter', 'Bosch', 99.9]]

    result = import_prices(xlsx_file(rows))

    assert result.created == 1
    part = Part.objects.get()
    assert (part.sku, part.retail_price) == ('12345', Decimal('99.90'))


def test_update_by_sku_and_by_normalized_sku():
    Part.objects.create(sku='OC-90', name='Old', manufacturer='MAHLE', retail_price='1.00')
    Part.objects.create(sku='BP1', name='Brake pads', manufacturer='Brembo', retail_price='900.00')

    result = import_prices(csv_file([HEADER, 'oc 90;New;MAHLE;2.00;;', 'BP1;Brake pads;Brembo;900.00;;']))

    assert (result.created, result.updated, result.unchanged) == (0, 1, 1)
    part = Part.objects.get(sku='OC-90')
    assert (part.name, part.retail_price) == ('New', Decimal('2.00'))


def test_row_errors_are_reported_and_valid_rows_loaded():
    lines = [
        HEADER,
        'A1;Good;Bosch;10;;',
        ';No sku;Bosch;10;;',
        'A2;Bad price;Bosch;abc;;',
        'A3;Negative;Bosch;-1;;',
        f'A4;{"x" * 256};Bosch;10;;',
        'A5;Precise;Bosch;1.005;;',
        'A6;Flag;Bosch;1;;maybe',
        'a-1;Duplicate;Bosch;10;;',
    ]

    result = import_prices(csv_file(lines))

    assert result.created == 1
    assert [(error.row, error.column) for error in result.errors] == [
        (3, 'sku'),
        (4, 'retail_price'),
        (5, 'retail_price'),
        (6, 'name'),
        (7, 'retail_price'),
        (8, 'is_active'),
        (9, 'sku'),
    ]
    assert 'row 2' in result.errors[-1].message
    assert list(Part.objects.values_list('sku', flat=True)) == ['A1']


def test_dry_run_changes_nothing():
    result = import_prices(csv_file([HEADER, 'A1;Filter;Bosch;10;;']), dry_run=True)

    assert result.created == 1
    assert not Part.objects.exists()


@pytest.mark.parametrize(
    ('upload', 'message'),
    [
        (SimpleUploadedFile('prices.txt', b'sku'), 'Unsupported file type'),
        (SimpleUploadedFile('prices.csv', b''), 'empty'),
        (SimpleUploadedFile('prices.csv', b'sku;name\nA1;B'), 'retail_price'),
        (SimpleUploadedFile('prices.csv', b'sku;name;manufacturer;retail_price\n\xc0;1;2;3'), 'UTF-8'),
    ],
)
def test_file_errors(upload, message):
    with pytest.raises(ImportFileError, match=message):
        import_prices(upload)


def test_thousand_rows(django_assert_max_num_queries):
    Part.objects.bulk_create(
        Part(sku=f'P{number:04d}', sku_normalized=f'P{number:04d}', name='Old', manufacturer='Bosch', retail_price=1)
        for number in range(0, 1000, 2)
    )
    lines = [HEADER] + [f'P{number:04d};Part {number};Bosch;{number}.99;;' for number in range(1000)]
    lines[10] = 'P0009;Part;Bosch;wrong;;'

    started = time.monotonic()
    with django_assert_max_num_queries(20):
        result = import_prices(csv_file(lines))

    assert time.monotonic() - started < 10
    assert (result.created, result.updated, len(result.errors)) == (499, 500, 1)
    assert Part.objects.count() == 999
    assert Stock.objects.count() == 499


@pytest.fixture
def import_url():
    return reverse('admin:catalog_part_import_price_list')


def make_staff(role):
    sync_roles()
    user = User.objects.create_user(f'{role.replace(" ", "").lower()}@example.com', 'Pass-12345')
    user.groups.add(Group.objects.get(name=role))
    sync_staff_flag(user)
    return user


def test_admin_import_page_and_log(admin_client, import_url):
    response = admin_client.post(import_url, {'file': csv_file([HEADER, 'A1;Filter;Bosch;10;;']), 'mode': 'load'})

    assert response.status_code == 200
    assert response.context['result'].created == 1
    assert LogEntry.objects.filter(change_message__contains='1 created').exists()


def test_admin_error_report_download(admin_client, import_url):
    admin_client.post(import_url, {'file': csv_file([HEADER, 'A1;Filter;Bosch;abc;;']), 'mode': 'check'})

    response = admin_client.get(reverse('admin:catalog_part_import_errors'))

    content = response.content.decode('utf-8')
    assert response['Content-Type'] == 'text/csv; charset=utf-8'
    assert '2;retail_price;Enter a number.' in content


@pytest.mark.parametrize(('role', 'status'), [(roles.PURCHASING_MANAGER, 200), (roles.SALES_MANAGER, 403)])
def test_import_permissions(client, import_url, role, status):
    client.force_login(make_staff(role))

    assert client.get(import_url).status_code == status
    changelist = client.get(reverse('admin:catalog_part_changelist')).content.decode()
    assert (import_url in changelist) is (status == 200)
