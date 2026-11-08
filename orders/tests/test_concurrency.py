import threading
from decimal import Decimal

import pytest
from django.db import connection

from core.testing import with_references
from orders.models import Order
from orders.services import CheckoutError, place_order
from warehouse.models import Stock

pytestmark = pytest.mark.django_db(transaction=True)


def run_concurrently(*calls):
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def worker(index, call):
        try:
            barrier.wait(timeout=10)
            results[index] = call()
        except Exception as error:
            results[index] = error
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(index, call)) for index, call in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return results


def checkout(customer, items, **overrides):
    data = {'payment_method': 'on_delivery', 'delivery_method': 'pickup', 'contact_phone': '+380501234567'}
    return lambda: place_order(customer, items, **with_references({**data, **overrides}))


def test_last_part_is_sold_once(person, company, make_part):
    part = make_part('A1', quantity=1)

    results = run_concurrently(checkout(person, {part.pk: 1}), checkout(company, {part.pk: 1}))

    orders = [result for result in results if isinstance(result, Order)]
    errors = [result for result in results if isinstance(result, CheckoutError)]
    assert len(orders) == 1, results
    assert len(errors) == 1, results
    assert 'only 0 pcs. available' in errors[0].messages[0]
    assert Order.objects.count() == 1
    stock = Stock.objects.get(part=part)
    assert (stock.quantity, stock.reserved) == (1, 1)


def test_credit_limit_is_not_exceeded_by_parallel_orders(company, make_part):
    first, second = make_part('A1', price='600.00'), make_part('B2', price='600.00')

    results = run_concurrently(
        checkout(company, {first.pk: 1}, payment_method='deferred'),
        checkout(company, {second.pk: 1}, payment_method='deferred'),
    )

    orders = [result for result in results if isinstance(result, Order)]
    errors = [result for result in results if isinstance(result, CheckoutError)]
    assert len(orders) == 1, results
    assert len(errors) == 1, results
    assert 'free credit limit 460.00 UAH' in errors[0].messages[0]
    assert Order.objects.get().total == Decimal('540.00')
