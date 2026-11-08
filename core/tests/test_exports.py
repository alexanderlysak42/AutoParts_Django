import io
from decimal import Decimal

import pytest
from django.test import override_settings
from openpyxl import load_workbook

from catalog.models import Part
from core.tests.test_admin_actions import run_action

pytestmark = pytest.mark.django_db


@pytest.fixture
def parts():
    return [
        Part.objects.create(sku=f'P-{number}', name=f'Деталь {number}', manufacturer='Bosch', retail_price='100.50')
        for number in range(3)
    ]


def test_export_xlsx(admin_client, parts):
    response = run_action(admin_client, 'admin:catalog_part_changelist', 'export_xlsx', parts[:2])

    assert response['Content-Type'].startswith('application/vnd.openxmlformats')
    assert response['Content-Disposition'].endswith('.xlsx"')
    sheet = load_workbook(io.BytesIO(response.content)).active
    assert sheet.max_row == 3
    assert sheet.freeze_panes == 'A2'
    prices = [row[3] for row in sheet.iter_rows(min_row=2, values_only=True)]
    assert all(isinstance(price, int | float | Decimal) for price in prices)


def test_export_pdf(admin_client, parts):
    response = run_action(admin_client, 'admin:catalog_part_changelist', 'export_pdf', parts[:2])

    assert response['Content-Type'] == 'application/pdf'
    assert response['Content-Disposition'].endswith('.pdf"')
    assert response.content.startswith(b'%PDF')


@override_settings(PDF_EXPORT_MAX_ROWS=1)
def test_export_pdf_row_limit(admin_client, parts):
    response = run_action(admin_client, 'admin:catalog_part_changelist', 'export_pdf', parts[:2], follow=True)

    assert response['Content-Type'].startswith('text/html')
    assert any('XLSX' in str(message) for message in response.context['messages'])
