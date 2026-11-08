import pytest

from customers.models import Customer
from orders.models import Order
from orders.services import change_order_status
from orders.tests.test_concurrency import run_concurrently

pytestmark = pytest.mark.django_db(transaction=True)


def test_parallel_confirmations_of_one_customer(make_order, company, make_part, manager):
    part = make_part('A1', price='100.00', quantity=20)
    first = make_order(company, {part.pk: 4}, payment_method='deferred')
    second = make_order(company, {part.pk: 4}, payment_method='deferred')
    Customer.objects.filter(pk=company.pk).update(credit_limit=first.total + second.total)

    results = run_concurrently(
        lambda: change_order_status(first, Order.Status.CONFIRMED, manager),
        lambda: change_order_status(second, Order.Status.CONFIRMED, manager),
    )

    assert all(isinstance(result, Order) for result in results), results
    assert set(Order.objects.values_list('status', flat=True)) == {Order.Status.CONFIRMED}
