from unittest import mock

import pytest
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.models import LogEntry
from django.urls import reverse
from django.utils import timezone

from orders import admin as orders_admin
from orders.models import Order
from orders.services import StatusChangeError, change_order_status
from warehouse.models import Stock

pytestmark = pytest.mark.django_db


@pytest.fixture
def stock_part(make_part):
    return make_part('A1', quantity=5)


@pytest.fixture
def order(make_order, person, stock_part):
    return make_order(person, {stock_part.pk: 3})


def reserved(part):
    return Stock.objects.get(part=part).reserved


def set_status(order, status):
    shipped_at = timezone.now() if status in Order.SHIPPED_STATUSES else None
    Order.objects.filter(pk=order.pk).update(status=status, shipped_at=shipped_at)


@pytest.mark.parametrize(
    ('current', 'new'),
    [
        (Order.Status.NEW, Order.Status.CONFIRMED),
        (Order.Status.NEW, Order.Status.AWAITING_PAYMENT),
        (Order.Status.PAID, Order.Status.CONFIRMED),
        (Order.Status.CONFIRMED, Order.Status.ASSEMBLED),
        (Order.Status.ASSEMBLED, Order.Status.SHIPPED),
        (Order.Status.SHIPPED, Order.Status.COMPLETED),
    ],
)
def test_allowed_transition(order, admin_user, current, new):
    set_status(order, current)

    changed = change_order_status(order, new, admin_user)

    assert changed.status == new
    order.refresh_from_db()
    assert order.status == new


@pytest.mark.parametrize(
    ('current', 'new'),
    [
        (Order.Status.NEW, Order.Status.SHIPPED),
        (Order.Status.CONFIRMED, Order.Status.NEW),
        (Order.Status.SHIPPED, Order.Status.CANCELLED),
        (Order.Status.CANCELLED, Order.Status.CONFIRMED),
        (Order.Status.COMPLETED, Order.Status.CANCELLED),
    ],
)
def test_forbidden_transition(order, admin_user, current, new):
    set_status(order, current)

    with pytest.raises(StatusChangeError):
        change_order_status(order, new, admin_user, 'Reason')

    order.refresh_from_db()
    assert order.status == current


def test_cancel_releases_reserve(order, admin_user, stock_part):
    assert reserved(stock_part) == 3

    change_order_status(order, Order.Status.CANCELLED, admin_user, '  Customer refused  ')

    order.refresh_from_db()
    assert (order.status, order.cancel_reason) == (Order.Status.CANCELLED, 'Customer refused')
    assert reserved(stock_part) == 0
    assert Stock.objects.get(part=stock_part).quantity == 5


def test_cancel_requires_reason(order, admin_user, stock_part):
    with pytest.raises(StatusChangeError):
        change_order_status(order, Order.Status.CANCELLED, admin_user, '   ')

    order.refresh_from_db()
    assert order.status == Order.Status.NEW
    assert reserved(stock_part) == 3


def test_cancelled_order_cannot_be_confirmed(order, admin_user):
    change_order_status(order, Order.Status.CANCELLED, admin_user, 'Duplicate')

    with pytest.raises(StatusChangeError):
        change_order_status(order, Order.Status.CONFIRMED, admin_user)


def test_status_change_is_logged(order, admin_user):
    change_order_status(order, Order.Status.CONFIRMED, admin_user)

    entry = LogEntry.objects.get()
    assert (entry.user, entry.object_id) == (admin_user, str(order.pk))
    assert 'status' in entry.get_change_message().lower()


def run_action(client, action, orders, **extra):
    return client.post(
        reverse('admin:orders_order_changelist'),
        {'action': action, ACTION_CHECKBOX_NAME: [order.pk for order in orders], **extra},
    )


def test_admin_confirm_uses_service(admin_client, admin_user, order):
    with mock.patch.object(orders_admin, 'change_order_status', wraps=orders_admin.change_order_status) as service:
        run_action(admin_client, 'mark_confirmed', [order])

    service.assert_called_once()
    assert service.call_args.args[1:] == (Order.Status.CONFIRMED, admin_user, '')
    order.refresh_from_db()
    assert order.status == Order.Status.CONFIRMED
    assert LogEntry.objects.count() == 1


def test_admin_cancel_asks_reason_and_releases_reserve(admin_client, order, stock_part):
    form_page = run_action(admin_client, 'mark_cancelled', [order])
    without_reason = run_action(admin_client, 'mark_cancelled', [order], apply='1', reason='')

    assert form_page.status_code == 200
    assert without_reason.status_code == 200
    assert without_reason.context['form'].errors
    order.refresh_from_db()
    assert order.status == Order.Status.NEW

    run_action(admin_client, 'mark_cancelled', [order], apply='1', reason='Out of stock at supplier')

    order.refresh_from_db()
    assert (order.status, order.cancel_reason) == (Order.Status.CANCELLED, 'Out of stock at supplier')
    assert reserved(stock_part) == 0
