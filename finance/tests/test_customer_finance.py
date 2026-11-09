from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from core.testing import return_lines, ship
from customers.models import Customer
from finance.models import CustomerPayment
from finance.services import (
    get_customer_finance,
    get_order_balance,
    get_overdue_orders,
    get_receivable,
)
from orders.models import CustomerReturn, Order
from orders.services import change_order_status, create_return_request

pytestmark = pytest.mark.django_db


@pytest.fixture
def company(company):
    Customer.objects.filter(pk=company.pk).update(credit_limit=Decimal('10000.00'), payment_delay_days=14)
    company.refresh_from_db()
    return company


@pytest.fixture
def part(make_part):
    return make_part('A1', price='1000.00', quantity=50)


@pytest.fixture
def deferred(make_order, company, part):
    def make(quantity=1):
        return make_order(company, {part.pk: quantity}, payment_method='deferred')

    return make


def pay(order, amount):
    return CustomerPayment.objects.create(
        customer=order.customer, order=order, amount=Decimal(amount), method='bank_transfer'
    )


def refund(order, quantity, manager):
    item = order.items.get()
    created = create_return_request(order.customer, order, return_lines({item.pk: (quantity, 'defect')}))
    CustomerReturn.objects.filter(pk__in=[ret.pk for ret in created]).update(
        status=CustomerReturn.Status.REFUNDED, reviewed_at=timezone.now()
    )


def test_receivable_counts_shipped_minus_payments_and_refunds(company, deferred, make_order, part, manager):
    shipped = ship(deferred(2), manager)
    completed = ship(deferred(1), manager, complete=True)
    deferred(3)
    cancelled = deferred(1)
    change_order_status(cancelled, 'cancelled', manager, 'Reason')
    pay(shipped, '500.00')
    refund(completed, 1, manager)

    assert shipped.total == Decimal('1800.00')
    assert completed.total == Decimal('900.00')
    assert get_receivable(company) == Decimal('1300.00')


def test_receivable_is_never_negative(company, deferred, manager):
    order = ship(deferred(1), manager)
    pay(order, '900.00')
    CustomerPayment.objects.create(customer=company, amount=Decimal('300.00'), method='bank_transfer')

    assert get_receivable(company) == Decimal('0.00')


def test_order_balance(company, deferred, manager):
    order = ship(deferred(2), manager)
    pay(order, '300.00')
    refund(order, 1, manager)

    assert get_order_balance(order) == Decimal('600.00')


def test_overdue_orders(company, deferred, manager):
    today = timezone.localdate()
    orders = [ship(deferred(quantity), manager) for quantity in (2, 1, 1, 1, 1)]
    for order, days_ago in zip(orders, (20, 30, 30, 14, 3), strict=True):
        Order.objects.filter(pk=order.pk).update(shipped_at=timezone.now() - timedelta(days=days_ago))
        order.refresh_from_db()
    overdue, partly_paid, paid = orders[:3]
    pay(partly_paid, '400.00')
    pay(paid, '900.00')
    deferred(1)

    result = get_overdue_orders(company, today)

    assert [order.pk for order in result] == [partly_paid.pk, overdue.pk]
    first, second = result
    assert (first.balance, first.days_overdue) == (Decimal('500.00'), 16)
    assert (second.balance, second.days_overdue) == (Decimal('1800.00'), 6)
    assert second.due_date == timezone.localdate(overdue.shipped_at) + timedelta(days=14)


def test_non_deferred_orders_are_never_overdue(company, make_order, part, manager):
    ship(make_order(company, {part.pk: 1}), manager, days_ago=60)

    assert get_overdue_orders(company) == []


def test_customer_finance_summary(company, deferred, manager):
    overdue = ship(deferred(2), manager, days_ago=20)
    pay(overdue, '800.00')
    deferred(3)

    finance = get_customer_finance(company)

    assert finance.credit_limit == Decimal('10000.00')
    assert finance.used == Decimal('1800.00') + Decimal('2700.00') - Decimal('800.00')
    assert finance.free == Decimal('10000.00') - finance.used
    assert finance.receivable == Decimal('1000.00')
    assert finance.overdue_total == Decimal('1000.00')
    assert finance.payment_delay_days == 14
