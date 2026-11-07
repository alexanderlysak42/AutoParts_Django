import pytest
from django.urls import reverse

from core.admin import DOCUMENT_NUMBER
from finance.models import CustomerPayment, SupplierPayment
from purchasing.models import SupplierReturn


@pytest.mark.parametrize(
    ('model', 'prefix'),
    [(CustomerPayment, 'ПК'), (SupplierPayment, 'ОП'), (SupplierReturn, 'ВП')],
)
def test_number_format(model, prefix):
    document = model(pk=45)

    assert document.number == f'{prefix}-000045'
    assert DOCUMENT_NUMBER.fullmatch(document.number).group(1) == '45'


def test_unsaved_document_has_no_number():
    assert CustomerPayment().number == ''


@pytest.mark.django_db
def test_admin_search_by_payment_number(admin_client, customer_payment):
    other = CustomerPayment.objects.create(
        customer=customer_payment.customer,
        order=customer_payment.order,
        amount=customer_payment.amount,
        method=CustomerPayment.Method.CASH,
    )

    response = admin_client.get(reverse('admin:finance_customerpayment_changelist'), {'q': customer_payment.number})

    assert list(response.context['cl'].result_list) == [customer_payment]
    assert other not in response.context['cl'].result_list
