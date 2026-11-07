import pytest

from purchasing.admin import SupplierForm

pytestmark = pytest.mark.django_db


def supplier_data(phone):
    return {'name': 'Supplier', 'address': '', 'phone': phone, 'edrpou': '87654321', 'is_active': 'on'}


@pytest.mark.parametrize(
    ('phone', 'expected'),
    [('050 123-45-67', '+380501234567'), ('0048 601 234 567', '+48601234567'), ('', '')],
)
def test_admin_form_normalizes_phone(phone, expected):
    form = SupplierForm(data=supplier_data(phone))

    assert form.is_valid(), form.errors
    assert form.save().phone == expected


def test_admin_form_rejects_invalid_phone():
    form = SupplierForm(data=supplier_data('12345'))

    assert not form.is_valid()
    assert list(form.errors) == ['phone']
