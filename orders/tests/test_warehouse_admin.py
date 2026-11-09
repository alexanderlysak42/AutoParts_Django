import pytest
from django.urls import reverse

from accounts import roles
from core.testing import make_staff
from orders.models import Order
from orders.services import change_order_status
from warehouse.models import Stock

pytestmark = pytest.mark.django_db


def test_keeper_assembles_and_ships(client, make_order, person, make_part, manager):
    part = make_part('A1', quantity=3)
    order = make_order(person, {part.pk: 2})
    change_order_status(order, Order.Status.CONFIRMED, manager)
    client.force_login(make_staff(roles.WAREHOUSE_KEEPER))
    url = reverse('admin:orders_order_changelist')

    client.post(url, {'action': 'mark_assembled', '_selected_action': [order.pk]})
    client.post(url, {'action': 'mark_shipped', '_selected_action': [order.pk]})

    order.refresh_from_db()
    assert order.status == Order.Status.SHIPPED
    assert Stock.objects.get(part=part).quantity == 1


def test_sales_manager_cannot_ship(client, make_order, person, make_part, manager):
    order = make_order(person, {make_part('A1').pk: 1})
    change_order_status(order, Order.Status.CONFIRMED, manager)
    client.force_login(make_staff(roles.SALES_MANAGER))

    client.post(
        reverse('admin:orders_order_changelist') + '?queue=all',
        {'action': 'mark_assembled', '_selected_action': [order.pk]},
    )

    order.refresh_from_db()
    assert order.status == Order.Status.CONFIRMED


def test_keeper_dashboard(client):
    client.force_login(make_staff(roles.WAREHOUSE_KEEPER))

    titles = [title for title, _count, _url in client.get(reverse('admin:index')).context['sales_counters']]

    assert 'To assemble' in titles and 'Purchases to receive' in titles
