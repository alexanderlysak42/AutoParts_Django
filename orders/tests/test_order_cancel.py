from decimal import Decimal

import pytest
from django.urls import reverse

from finance.models import CustomerPayment, CustomerRefund
from orders.models import Order
from orders.services import StatusChangeError, change_order_status
from warehouse.models import Stock

pytestmark = pytest.mark.django_db


@pytest.fixture
def order(make_order, person, make_part):
    return make_order(person, {make_part('A1', price='200.00').pk: 2})


def pay(order, amount):
    CustomerPayment.objects.create(
        customer=order.customer, order=order, amount=Decimal(amount), method=CustomerPayment.Method.CASH
    )


def test_reason_is_required(order, manager):
    with pytest.raises(StatusChangeError):
        change_order_status(order, Order.Status.CANCELLED, manager, '  ')


def test_cancel_without_payments_creates_no_refund(order, manager):
    change_order_status(order, Order.Status.CANCELLED, manager, 'Customer changed mind')

    assert not CustomerRefund.objects.exists()
    assert Stock.objects.get(part__sku='A1').reserved == 0


@pytest.mark.parametrize('paid', ['400.00', '150.00'])
def test_refund_equals_paid_amount(order, manager, paid):
    pay(order, paid)

    change_order_status(order, Order.Status.CANCELLED, manager, 'Out of stock')

    refund = CustomerRefund.objects.get()
    assert (refund.amount, refund.order, refund.customer, refund.created_by) == (
        Decimal(paid),
        order,
        order.customer,
        manager,
    )
    assert refund.status == CustomerRefund.Status.PENDING
    assert refund.reason == 'Out of stock'
    assert refund.number == f'ВК-{refund.pk:06d}'


def test_cancelled_order_cannot_be_cancelled_again(order, manager):
    change_order_status(order, Order.Status.CANCELLED, manager, 'First')

    with pytest.raises(StatusChangeError):
        change_order_status(order, Order.Status.CANCELLED, manager, 'Second')


def test_bulk_cancel_reports_each_order(admin_client, make_order, person, make_part, manager):
    first = make_order(person, {make_part('A1').pk: 1})
    second = make_order(person, {make_part('B2').pk: 1})
    pay(first, '100.00')
    change_order_status(second, Order.Status.CANCELLED, manager, 'Earlier')
    url = reverse('admin:orders_order_changelist')

    preview = admin_client.post(url, {'action': 'mark_cancelled', '_selected_action': [first.pk, second.pk]})
    assert 'A refund of 100.00 UAH' in preview.content.decode()

    response = admin_client.post(
        url,
        {'action': 'mark_cancelled', '_selected_action': [first.pk, second.pk], 'apply': '1', 'reason': 'Closed'},
        follow=True,
    )

    messages = [str(message) for message in response.context['messages']]
    assert any('processed: 1' in message for message in messages)
    assert any(second.number in message for message in messages)
    assert CustomerRefund.objects.get().order == first
