import pytest
from django.utils import timezone

from orders.models import Order
from orders.services import StatusChangeError, change_order_status

pytestmark = pytest.mark.django_db


def history(order):
    return list(order.status_changes.values_list('status', 'changed_by__email', 'comment'))


def test_place_order_writes_new_status(make_order, person, make_part):
    order = make_order(person, {make_part('A1').pk: 1})

    assert history(order) == [(Order.Status.NEW, person.user.email, '')]
    assert order.status_changes.get().changed_at == order.ordered_at


def test_each_status_change_is_recorded(make_order, person, make_part, manager):
    order = make_order(person, {make_part('A1').pk: 1})

    for status in (Order.Status.CONFIRMED, Order.Status.ASSEMBLED, Order.Status.SHIPPED, Order.Status.COMPLETED):
        change_order_status(order, status, manager)

    assert [status for status, _email, _comment in history(order)] == [
        Order.Status.NEW,
        Order.Status.CONFIRMED,
        Order.Status.ASSEMBLED,
        Order.Status.SHIPPED,
        Order.Status.COMPLETED,
    ]
    assert {email for _status, email, _comment in history(order)[1:]} == {manager.email}


def test_cancel_reason_is_stored_in_history(make_order, person, make_part, manager):
    order = make_order(person, {make_part('A1').pk: 1})

    change_order_status(order, Order.Status.CANCELLED, manager, 'Duplicate')

    assert history(order)[-1] == (Order.Status.CANCELLED, manager.email, 'Duplicate')


def test_shipment_sets_shipped_at(make_order, person, make_part, manager):
    order = make_order(person, {make_part('A1').pk: 1})
    change_order_status(order, Order.Status.CONFIRMED, manager)
    change_order_status(order, Order.Status.ASSEMBLED, manager)
    assert Order.objects.get(pk=order.pk).shipped_at is None

    before = timezone.now()
    change_order_status(order, Order.Status.SHIPPED, manager)

    order.refresh_from_db()
    assert order.shipped_at >= before
    shipped_at = order.shipped_at
    change_order_status(order, Order.Status.COMPLETED, manager)
    order.refresh_from_db()
    assert order.shipped_at == shipped_at


def test_failed_change_writes_nothing(make_order, person, make_part, manager):
    order = make_order(person, {make_part('A1').pk: 1})

    with pytest.raises(StatusChangeError):
        change_order_status(order, Order.Status.SHIPPED, manager)

    assert len(history(order)) == 1
