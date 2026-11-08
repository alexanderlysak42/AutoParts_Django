from decimal import Decimal

import pytest

from accounts import roles
from core.testing import make_staff, ship
from finance.models import CustomerPayment
from orders.models import Order
from orders.selectors import confirmation_check
from orders.services import StatusChangeError, change_order_status

pytestmark = pytest.mark.django_db


@pytest.fixture
def sales():
    return make_staff(roles.SALES_MANAGER)


def pay(order):
    CustomerPayment.objects.create(
        customer=order.customer, order=order, amount=order.total, method=CustomerPayment.Method.CARD
    )


def test_confirm_on_delivery_from_new(
    make_order, person, make_part, sales, mailoutbox, django_capture_on_commit_callbacks
):
    order = make_order(person, {make_part('A1').pk: 1})

    with django_capture_on_commit_callbacks(execute=True):
        change_order_status(order, Order.Status.CONFIRMED, sales, comment=' Call first ')

    order.refresh_from_db()
    change = order.status_changes.last()
    assert order.status == Order.Status.CONFIRMED
    assert (change.changed_by, change.comment) == (sales, 'Call first')
    assert len(mailoutbox) == 1
    assert order.number in mailoutbox[0].subject
    assert mailoutbox[0].to == [person.user.email]


def test_email_is_sent_only_after_commit(
    make_order, person, make_part, sales, mailoutbox, django_capture_on_commit_callbacks
):
    order = make_order(person, {make_part('A1').pk: 1})

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        change_order_status(order, Order.Status.CONFIRMED, sales)

    assert mailoutbox == []
    assert len(callbacks) == 1


def test_online_order_needs_payment(make_order, person, make_part, sales):
    order = make_order(person, {make_part('A1').pk: 1}, payment_method='online')

    with pytest.raises(StatusChangeError, match='has not been paid'):
        change_order_status(order, Order.Status.CONFIRMED, sales)

    change_order_status(order, Order.Status.AWAITING_PAYMENT, sales)
    pay(order)
    change_order_status(order, Order.Status.PAID, sales)
    change_order_status(order, Order.Status.CONFIRMED, sales)
    order.refresh_from_db()
    assert order.status == Order.Status.CONFIRMED


def test_expected_status_protects_from_double_processing(make_order, person, make_part, sales):
    order = make_order(person, {make_part('A1').pk: 1})
    change_order_status(order, Order.Status.CONFIRMED, sales, expected_status=Order.Status.NEW)

    with pytest.raises(StatusChangeError, match='already been changed'):
        change_order_status(order, Order.Status.CANCELLED, sales, reason='Late', expected_status=Order.Status.NEW)

    order.refresh_from_db()
    assert order.status == Order.Status.CONFIRMED


def test_confirmation_check_explains_why(make_order, person, make_part):
    order = make_order(person, {make_part('A1').pk: 1}, payment_method='online')

    check = confirmation_check(order)

    assert not check.can_confirm
    assert 'has not been paid' in check.reasons[0]
    assert check.finance is None


def test_confirmation_check_shows_company_finance(make_order, company, make_part):
    order = make_order(company, {make_part('A1').pk: 1}, payment_method='deferred')

    check = confirmation_check(order)

    assert check.can_confirm
    assert check.finance.credit_limit == Decimal('1000.00')
    assert check.exposure == order.total


def test_overdue_customer_gets_warning_but_can_confirm(make_order, company, make_part, sales):
    part = make_part('A1', price='100.00')
    ship(make_order(company, {part.pk: 1}, payment_method='deferred'), sales, days_ago=5)
    order = make_order(company, {part.pk: 1}, payment_method='deferred')

    check = confirmation_check(order)

    assert check.can_confirm
    assert 'overdue' in check.warnings[0]
