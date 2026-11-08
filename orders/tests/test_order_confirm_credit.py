from decimal import Decimal

import pytest

from customers.models import Customer
from finance.models import CustomerPayment
from orders.models import Order
from orders.services import StatusChangeError, change_order_status

pytestmark = pytest.mark.django_db


def set_limit(customer, amount):
    Customer.objects.filter(pk=customer.pk).update(credit_limit=Decimal(amount))


def test_exposure_equal_to_limit_is_allowed(make_order, company, make_part, manager):
    order = make_order(company, {make_part('A1', price='100.00').pk: 5}, payment_method='deferred')
    set_limit(company, order.total)

    change_order_status(order, Order.Status.CONFIRMED, manager)


def test_reduced_limit_blocks_confirmation(make_order, company, make_part, manager):
    order = make_order(company, {make_part('A1', price='100.00').pk: 5}, payment_method='deferred')
    set_limit(company, '300.00')

    with pytest.raises(StatusChangeError) as error:
        change_order_status(order, Order.Status.CONFIRMED, manager)

    assert 'over by 150.00 UAH' in str(error.value)
    order.refresh_from_db()
    assert order.status == Order.Status.NEW


def test_other_unpaid_orders_count(make_order, company, make_part, manager):
    part = make_part('A1', price='100.00')
    make_order(company, {part.pk: 4}, payment_method='deferred')
    second = make_order(company, {part.pk: 4}, payment_method='deferred')
    set_limit(company, '700.00')

    with pytest.raises(StatusChangeError):
        change_order_status(second, Order.Status.CONFIRMED, manager)


def test_payment_reduces_exposure(make_order, company, make_part, manager):
    part = make_part('A1', price='100.00')
    first = make_order(company, {part.pk: 4}, payment_method='deferred')
    second = make_order(company, {part.pk: 4}, payment_method='deferred')
    set_limit(company, '700.00')
    CustomerPayment.objects.create(
        customer=company, order=first, amount=first.total, method=CustomerPayment.Method.BANK_TRANSFER
    )

    change_order_status(second, Order.Status.CONFIRMED, manager)
