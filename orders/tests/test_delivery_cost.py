from decimal import Decimal

import pytest
from django.test import override_settings

from core.testing import CHECKOUT_DATA
from orders.forms import CheckoutForm
from orders.services import CheckoutError
from orders.tests.fakes import FixedProvider
from warehouse.models import Stock

pytestmark = pytest.mark.django_db

FIXED = override_settings(DELIVERY_PROVIDER='orders.tests.fakes.FixedProvider')
BROKEN = override_settings(DELIVERY_PROVIDER='orders.tests.fakes.BrokenProvider')


@pytest.fixture(autouse=True)
def reset_calls():
    FixedProvider.calls.clear()


def courier(**overrides):
    return {
        'delivery_method': 'courier',
        'delivery_warehouse': 'Відділення №1',
        'delivery_warehouse_ref': 'warehouse-ref',
        **overrides,
    }


@FIXED
def test_cost_from_provider_is_saved(make_order, person, make_part):
    part = make_part('A1')
    part.weight_kg = Decimal('2.500')
    part.save()

    order = make_order(person, {part.pk: 2}, **courier(delivery_city='Lviv', delivery_city_ref='lviv-ref'))

    assert order.delivery_cost == Decimal('99.00')
    assert order.total == Decimal('299.00')
    assert (order.delivery_city, order.delivery_city_ref) == ('Lviv', 'lviv-ref')
    assert FixedProvider.calls == [('lviv-ref', Decimal('5.000'), Decimal('200.00'))]


@FIXED
def test_city_is_required(make_order, person, make_part):
    with pytest.raises(CheckoutError) as error:
        make_order(person, {make_part('A1').pk: 1}, **courier())

    assert error.value.messages == ['Select a delivery city.']


@BROKEN
def test_provider_error_keeps_stock(make_order, person, make_part):
    part = make_part('A1')

    with pytest.raises(CheckoutError) as error:
        make_order(person, {part.pk: 1}, **courier(delivery_city_ref='lviv-ref'))

    assert error.value.messages == ['Delivery service is down']
    assert Stock.objects.get(part=part).reserved == 0
    assert not person.orders.exists()


@FIXED
@override_settings(FREE_DELIVERY_FROM=Decimal('100.00'))
def test_free_delivery_does_not_call_provider(make_order, person, make_part):
    order = make_order(person, {make_part('A1').pk: 1}, **courier(delivery_city_ref='lviv-ref'))

    assert order.delivery_cost == Decimal('0.00')
    assert FixedProvider.calls == []


@FIXED
def test_pickup_does_not_call_provider(make_order, person, make_part):
    order = make_order(person, {make_part('A1').pk: 1})

    assert order.delivery_cost == Decimal('0.00')
    assert FixedProvider.calls == []
    assert order.delivery_city_ref == ''


def test_city_field_hidden_for_flat_rate(person):
    assert 'delivery_city' not in CheckoutForm(customer=person).fields


@FIXED
def test_city_must_be_selected_from_list(person):
    data = {**CHECKOUT_DATA, **courier(delivery_city='Lviv')}

    form = CheckoutForm(data, customer=person)

    assert not form.is_valid()
    assert 'delivery_city' in form.errors
