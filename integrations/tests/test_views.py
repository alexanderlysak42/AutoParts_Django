from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse

from orders.models import Cart, CartItem

pytestmark = pytest.mark.django_db

QUOTE_URL = reverse('integrations:delivery_quote')
CITIES_URL = reverse('integrations:city_search')


@pytest.fixture
def cart(person, make_part):
    cart = Cart.objects.create(customer=person)
    CartItem.objects.create(cart=cart, part=make_part('A1', price='200.00'), quantity=2)
    return cart


def test_anonymous_is_redirected(client):
    assert client.get(QUOTE_URL).status_code == 302


def test_staff_is_forbidden(client):
    client.force_login(get_user_model().objects.create_user('staff@example.com', 'Pass-12345', is_staff=True))

    assert client.get(QUOTE_URL).status_code == 403


@override_settings(DELIVERY_COST=Decimal('150.00'), FREE_DELIVERY_FROM=Decimal('3000.00'))
def test_flat_rate_quote(person_client, cart):
    response = person_client.get(QUOTE_URL, {'method': 'courier'})

    assert response.json() == {'cost': '150.00'}


def test_pickup_quote_is_zero(person_client, cart):
    assert person_client.get(QUOTE_URL, {'method': 'pickup'}).json() == {'cost': '0.00'}


@override_settings(DELIVERY_PROVIDER='orders.tests.fakes.BrokenProvider')
def test_provider_error_returns_502(person_client, cart):
    response = person_client.get(QUOTE_URL, {'method': 'courier', 'city_ref': 'lviv-ref'})

    assert response.status_code == 502
    assert response.json() == {'error': 'Delivery service is down'}


@override_settings(DELIVERY_PROVIDER='orders.tests.fakes.FixedProvider')
def test_quote_uses_city(person_client, cart):
    response = person_client.get(QUOTE_URL, {'method': 'courier', 'city_ref': 'lviv-ref'})

    assert response.json() == {'cost': '99.00'}


def test_city_search_without_provider_is_empty(person_client):
    assert person_client.get(CITIES_URL, {'q': 'Lviv'}).json() == {'cities': []}
