from decimal import Decimal

import pytest
from django.test import override_settings
from django.utils import timezone

from core.testing import return_lines, ship
from orders.models import CustomerReturn, Order
from orders.services import ReturnRequestError, change_order_status, create_return_request

pytestmark = pytest.mark.django_db


@pytest.fixture
def parts(make_part):
    return make_part('A1', price='200.00'), make_part('B2', price='50.00')


@pytest.fixture
def order(make_order, company, parts, manager):
    first, second = parts
    return ship(make_order(company, {first.pk: 2, second.pk: 3}), manager)


def items(order):
    return {item.part.sku: item for item in order.items.select_related('part')}


def request(order, customer, lines, comment=''):
    return create_return_request(customer, order, return_lines(lines), comment)


def test_return_request_is_created(order, company):
    first, second = items(order)['A1'], items(order)['B2']

    created = request(order, company, {first.pk: (1, 'wrong_part'), second.pk: (0, '')}, '  Did not fit  ')

    assert len(created) == 1
    ret = CustomerReturn.objects.get()
    assert (ret.order_item, ret.quantity, ret.reason_id, ret.status) == (first, 1, 'wrong_part', 'requested')
    assert ret.refund_amount == Decimal('180.00')
    assert ret.comment == 'Did not fit'
    assert ret.number == f'В-{ret.pk:06d}'
    assert not ret.is_defective


def test_several_items_in_one_request(order, company):
    first, second = items(order)['A1'], items(order)['B2']

    request(order, company, {first.pk: (2, 'defect'), second.pk: (3, 'not_needed')})

    assert CustomerReturn.objects.count() == 2
    assert sum(CustomerReturn.objects.values_list('refund_amount', flat=True)) == Decimal('495.00')


def test_cannot_return_more_than_bought(order, company):
    first = items(order)['A1']

    with pytest.raises(ReturnRequestError) as error:
        request(order, company, {first.pk: (3, 'defect')})

    assert error.value.messages == ['Part A1: you can return at most 2 pcs.']
    assert not CustomerReturn.objects.exists()


def test_previous_requests_are_counted(order, company):
    first = items(order)['A1']
    request(order, company, {first.pk: (1, 'defect')})

    with pytest.raises(ReturnRequestError) as error:
        request(order, company, {first.pk: (2, 'defect')})

    assert 'at most 1 pcs.' in error.value.messages[0]
    request(order, company, {first.pk: (1, 'defect')})
    assert CustomerReturn.objects.count() == 2


def test_rejected_request_frees_quantity(order, company):
    first = items(order)['A1']
    request(order, company, {first.pk: (2, 'defect')})
    CustomerReturn.objects.update(status=CustomerReturn.Status.REJECTED, reviewed_at=timezone.now())

    request(order, company, {first.pk: (2, 'defect')})

    assert CustomerReturn.objects.filter(status='requested').count() == 1


@pytest.mark.parametrize('status', [Order.Status.NEW, Order.Status.CONFIRMED, Order.Status.CANCELLED])
def test_order_must_be_shipped(make_order, company, parts, manager, status):
    order = make_order(company, {parts[0].pk: 1})
    if status == Order.Status.CANCELLED:
        change_order_status(order, status, manager, 'Reason')
    elif status != Order.Status.NEW:
        change_order_status(order, status, manager)

    with pytest.raises(ReturnRequestError) as error:
        request(order, company, {order.items.get().pk: (1, 'defect')})

    assert error.value.messages == ['Only shipped orders can be returned.']


def test_completed_order_can_be_returned(make_order, company, parts, manager):
    order = ship(make_order(company, {parts[0].pk: 1}), manager, complete=True)

    request(order, company, {order.items.get().pk: (1, 'defect')})

    assert CustomerReturn.objects.count() == 1


@override_settings(RETURN_PERIOD_DAYS=14)
@pytest.mark.parametrize(('days_ago', 'allowed'), [(14, True), (15, False)])
def test_return_period(make_order, company, parts, manager, days_ago, allowed):
    order = ship(make_order(company, {parts[0].pk: 1}), manager, days_ago=days_ago)
    line = {order.items.get().pk: (1, 'defect')}

    if allowed:
        request(order, company, line)
        assert CustomerReturn.objects.count() == 1
    else:
        with pytest.raises(ReturnRequestError) as error:
            request(order, company, line)
        assert error.value.messages[0].startswith('The return period ended on')


def test_foreign_order_is_rejected(order, person):
    with pytest.raises(ReturnRequestError) as error:
        request(order, person, {items(order)['A1'].pk: (1, 'defect')})

    assert error.value.messages == ['Order not found.']


def test_item_of_other_order_is_rejected(order, company, make_order, parts, manager):
    other = ship(make_order(company, {parts[0].pk: 1}), manager)

    with pytest.raises(ReturnRequestError) as error:
        request(order, company, {other.items.get().pk: (1, 'defect')})

    assert error.value.messages == ['The part is not in this order.']


def test_nothing_selected(order, company):
    with pytest.raises(ReturnRequestError) as error:
        request(order, company, {items(order)['A1'].pk: (0, 'defect')})

    assert error.value.messages == ['Select at least one part to return.']


def test_reason_is_required(order, company):
    with pytest.raises(ReturnRequestError) as error:
        request(order, company, {items(order)['A1'].pk: (1, '')})

    assert error.value.messages == ['Part A1: select a return reason.']


def test_errors_create_nothing(order, company):
    first, second = items(order)['A1'], items(order)['B2']

    with pytest.raises(ReturnRequestError):
        request(order, company, {first.pk: (1, 'defect'), second.pk: (9, 'defect')})

    assert not CustomerReturn.objects.exists()
