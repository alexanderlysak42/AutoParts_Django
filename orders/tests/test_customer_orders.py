import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.testing import ship
from orders.models import CustomerReturn, Order
from orders.services import change_order_status

pytestmark = pytest.mark.django_db


@pytest.fixture
def part(make_part):
    return make_part('A1', price='100.00', quantity=200)


@pytest.fixture
def orders(make_order, person, part, manager):
    new = make_order(person, {part.pk: 1})
    completed = ship(make_order(person, {part.pk: 2}), manager, complete=True)
    cancelled = make_order(person, {part.pk: 1})
    change_order_status(cancelled, Order.Status.CANCELLED, manager, 'Out of stock')
    shipped = ship(make_order(person, {part.pk: 3}), manager)
    return {'new': new, 'completed': completed, 'cancelled': cancelled, 'shipped': shipped}


def listed(client, **params):
    response = client.get(reverse('cabinet_orders'), params)
    return [order.pk for order in response.context['page'].object_list]


@pytest.mark.parametrize(
    ('group', 'expected'),
    [
        ('', ['shipped', 'cancelled', 'completed', 'new']),
        ('active', ['shipped', 'new']),
        ('completed', ['completed']),
        ('cancelled', ['cancelled']),
        ('unknown', ['shipped', 'cancelled', 'completed', 'new']),
    ],
)
def test_status_groups(person_client, orders, group, expected):
    assert listed(person_client, status=group) == [orders[name].pk for name in expected]


def test_search_by_number(person_client, orders):
    order = orders['completed']

    assert listed(person_client, q=order.number) == [order.pk]
    assert listed(person_client, q=str(order.pk)) == [order.pk]
    assert listed(person_client, q='abc') == []


def test_pagination(person_client, make_order, person, part):
    for _number in range(21):
        make_order(person, {part.pk: 1})

    first = person_client.get(reverse('cabinet_orders'))
    second = person_client.get(reverse('cabinet_orders'), {'page': 2})

    assert len(first.context['page'].object_list) == 20
    assert len(second.context['page'].object_list) == 1


def test_list_queries_do_not_grow(person_client, make_order, person, part):
    make_order(person, {part.pk: 1})
    with CaptureQueriesContext(connection) as one:
        person_client.get(reverse('cabinet_orders'))
    for _number in range(5):
        make_order(person, {part.pk: 2})
    with CaptureQueriesContext(connection) as many:
        response = person_client.get(reverse('cabinet_orders'))

    assert len(response.context['page'].object_list) == 6
    assert response.context['page'].object_list[0].items_count == 1
    assert len(many) == len(one)


def test_order_detail_shows_history_and_items(person_client, orders, part):
    order = orders['shipped']
    Order.objects.filter(pk=order.pk).update(waybill_number='20450000000001')

    response = person_client.get(reverse('cabinet_order', args=[order.pk]))

    html = response.content.decode()
    assert [change.status for change in response.context['order'].status_changes.all()] == [
        Order.Status.NEW,
        Order.Status.CONFIRMED,
        Order.Status.ASSEMBLED,
        Order.Status.SHIPPED,
    ]
    assert part.sku in html
    assert '20450000000001' in html
    assert 'href="https://novaposhta.ua/tracking/?cargo_number=20450000000001"' in html
    assert response.context['can_return']
    assert reverse('cabinet_order_return', args=[order.pk]) in html


def test_order_without_waybill(person_client, orders):
    response = person_client.get(reverse('cabinet_order', args=[orders['new'].pk]))

    html = response.content.decode()
    assert 'will appear after shipment' in html
    assert 'novaposhta' not in html
    assert not response.context['can_return']


def test_cancelled_order_shows_reason(person_client, orders):
    html = person_client.get(reverse('cabinet_order', args=[orders['cancelled'].pk])).content.decode()

    assert 'Out of stock' in html


def test_order_detail_queries_do_not_grow(person_client, make_order, person, make_part, manager):
    small = ship(make_order(person, {make_part('S1').pk: 1}), manager)
    big = ship(make_order(person, {make_part(f'B{number}').pk: 1 for number in range(5)}), manager)

    with CaptureQueriesContext(connection) as one:
        person_client.get(reverse('cabinet_order', args=[small.pk]))
    with CaptureQueriesContext(connection) as many:
        person_client.get(reverse('cabinet_order', args=[big.pk]))

    assert len(many) == len(one)


def test_return_form_creates_request(person_client, orders):
    order = orders['shipped']
    item = order.items.get()

    page = person_client.get(reverse('cabinet_order_return', args=[order.pk]))
    response = person_client.post(
        reverse('cabinet_order_return', args=[order.pk]),
        {f'quantity_{item.pk}': '2', f'reason_{item.pk}': 'wrong_part', 'comment': 'Wrong size'},
    )

    assert page.status_code == 200
    assert response.status_code == 302
    assert response.url == reverse('cabinet_order', args=[order.pk])
    ret = CustomerReturn.objects.get()
    assert (ret.quantity, ret.comment) == (2, 'Wrong size')
    detail = person_client.get(response.url)
    messages = [str(message) for message in detail.context['messages']]
    assert any(ret.number in message for message in messages)
    assert 'returned or requested: 2 pcs.' in detail.content.decode()


@pytest.mark.parametrize(
    ('quantity', 'reason', 'error'),
    [
        ('4', 'defect', 'You can return at most 3 pcs.'),
        ('1', '', 'Select a return reason.'),
        ('0', '', 'Select at least one part to return.'),
        ('-1', 'defect', 'Ensure this value is greater than or equal to 0.'),
    ],
)
def test_return_form_errors(person_client, orders, quantity, reason, error):
    order = orders['shipped']
    item = order.items.get()

    response = person_client.post(
        reverse('cabinet_order_return', args=[order.pk]),
        {f'quantity_{item.pk}': quantity, f'reason_{item.pk}': reason, 'comment': 'Keep me'},
    )

    assert response.status_code == 200
    assert error in response.content.decode()
    assert 'Keep me' in response.content.decode()
    assert not CustomerReturn.objects.exists()


def test_return_form_uses_current_availability(person_client, orders):
    order = orders['shipped']
    item = order.items.get()
    url = reverse('cabinet_order_return', args=[order.pk])
    person_client.get(url)
    CustomerReturn.objects.create(
        order_item=item, quantity=2, reason_id='defect', refund_amount=item.sale_price * 2, return_date=order.ordered_at
    )

    response = person_client.post(url, {f'quantity_{item.pk}': '3', f'reason_{item.pk}': 'defect'})

    assert response.status_code == 200
    assert re.search(r'at most 1 pcs\.', response.content.decode())
    assert CustomerReturn.objects.count() == 1


def test_not_shipped_order_cannot_be_returned(person_client, orders):
    response = person_client.get(reverse('cabinet_order_return', args=[orders['new'].pk]))

    assert response.status_code == 302
    assert response.url == reverse('cabinet_order', args=[orders['new'].pk])


def test_dashboard(person_client, orders):
    response = person_client.get(reverse('cabinet'))

    assert len(response.context['orders']) == 4
    assert response.context['finance'] is None


def test_placed_page_links_to_order(person_client, orders):
    order = orders['new']

    html = person_client.get(reverse('orders:placed', args=[order.pk])).content.decode()

    assert reverse('cabinet_order', args=[order.pk]) in html
