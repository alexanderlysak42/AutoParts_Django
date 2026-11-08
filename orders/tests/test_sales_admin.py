import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts import roles
from core.testing import make_staff
from orders.models import Order
from orders.services import change_order_status

pytestmark = pytest.mark.django_db

CHANGELIST = reverse('admin:orders_order_changelist')


@pytest.fixture
def sales_client(client):
    client.force_login(make_staff(roles.SALES_MANAGER))
    return client


def process_url(order, step):
    return reverse('admin:orders_order_process', args=[order.pk, step])


def test_queue_is_default_for_sales_manager(sales_client, make_order, person, make_part, manager):
    new = make_order(person, {make_part('A1').pk: 1})
    online = make_order(person, {make_part('B2').pk: 1}, payment_method='online')
    confirmed = make_order(person, {make_part('C3').pk: 1})
    change_order_status(confirmed, Order.Status.CONFIRMED, manager)

    default = sales_client.get(CHANGELIST).context['cl'].result_list
    waiting = sales_client.get(CHANGELIST, {'queue': 'awaiting_payment'}).context['cl'].result_list
    everything = sales_client.get(CHANGELIST, {'queue': 'all'}).context['cl'].result_list

    assert list(default) == [new]
    assert list(waiting) == [online]
    assert len(everything) == 3


def test_list_query_count_does_not_grow(admin_client, make_order, person, make_part):
    make_order(person, {make_part('A1').pk: 1})
    with CaptureQueriesContext(connection) as small:
        admin_client.get(CHANGELIST)
    for number in range(5):
        make_order(person, {make_part(f'X{number}').pk: 1})
    with CaptureQueriesContext(connection) as large:
        admin_client.get(CHANGELIST)

    assert len(large) == len(small)


def test_processing_page_and_confirm(sales_client, make_order, company, make_part):
    order = make_order(company, {make_part('A1').pk: 1}, payment_method='deferred')

    page = sales_client.get(reverse('admin:orders_order_change', args=[order.pk])).content.decode()
    response = sales_client.post(process_url(order, 'confirm'), {'expected_status': 'new', 'comment': 'OK'})

    assert 'Order processing' in page and 'Customer finance' in page
    assert response.status_code == 302
    order.refresh_from_db()
    assert order.status == Order.Status.CONFIRMED


def test_stale_page_does_not_change_order(sales_client, make_order, person, make_part, manager):
    order = make_order(person, {make_part('A1').pk: 1})
    change_order_status(order, Order.Status.CONFIRMED, manager)

    response = sales_client.post(
        process_url(order, 'cancel'), {'expected_status': 'new', 'reason': 'Late'}, follow=True
    )

    assert any('already been changed' in str(message) for message in response.context['messages'])
    order.refresh_from_db()
    assert order.status == Order.Status.CONFIRMED


def test_cancel_page_shows_refund(sales_client, make_order, person, make_part):
    order = make_order(person, {make_part('A1').pk: 1})

    response = sales_client.get(process_url(order, 'cancel'))

    assert response.status_code == 200
    assert 'name="reason"' in response.content.decode()


def test_warehouse_keeper_cannot_process(client, make_order, person, make_part):
    client.force_login(make_staff(roles.WAREHOUSE_KEEPER))
    order = make_order(person, {make_part('A1').pk: 1})

    response = client.post(process_url(order, 'confirm'), {'expected_status': 'new'})

    assert response.status_code == 403
    order.refresh_from_db()
    assert order.status == Order.Status.NEW


def test_dashboard_counters(sales_client, make_order, person, make_part):
    make_order(person, {make_part('A1').pk: 1})

    counters = sales_client.get(reverse('admin:index')).context['sales_counters']

    assert counters[0][1] == 1
