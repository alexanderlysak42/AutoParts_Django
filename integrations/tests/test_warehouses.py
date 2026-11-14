import io
import json
from unittest import mock

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from core.testing import with_references
from orders.forms import CheckoutForm
from orders.services import CheckoutError, place_order

pytestmark = pytest.mark.django_db

DEMO = override_settings(DELIVERY_PROVIDER='integrations.delivery.DemoDeliveryProvider')
NP = override_settings(
    DELIVERY_PROVIDER='integrations.delivery.NovaPoshtaProvider',
    NOVA_POSHTA_API_KEY='key',
    NOVA_POSHTA_SENDER_CITY_REF='sender-city',
)
URL = reverse('integrations:warehouse_search')


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_anonymous_is_redirected(client):
    assert client.get(URL).status_code == 302


@DEMO
def test_demo_warehouses(person_client):
    response = person_client.get(URL, {'city_ref': 'demo-kyiv', 'q': '1'})

    names = [item['name'] for item in response.json()['warehouses']]
    assert names == ['Відділення №1', 'Відділення №10']


@DEMO
def test_no_city_gives_empty_list(person_client):
    assert person_client.get(URL).json() == {'warehouses': []}


@NP
def test_nova_poshta_warehouses(person_client):
    body = {'success': True, 'data': [{'Ref': 'w1', 'Description': 'Відділення №1: вул. Хрещатик, 1'}], 'errors': []}

    with mock.patch(
        'integrations.delivery.urllib.request.urlopen', return_value=FakeResponse(json.dumps(body).encode())
    ) as urlopen:
        response = person_client.get(URL, {'city_ref': 'city-ref', 'q': '1'})

    assert response.json() == {'warehouses': [{'ref': 'w1', 'name': 'Відділення №1: вул. Хрещатик, 1'}]}
    sent = json.loads(urlopen.call_args.args[0].data)
    assert sent['calledMethod'] == 'getWarehouses'
    assert sent['methodProperties']['CityRef'] == 'city-ref'


@NP
def test_nova_poshta_unavailable(person_client):
    with mock.patch('integrations.delivery.urllib.request.urlopen', side_effect=TimeoutError):
        response = person_client.get(URL, {'city_ref': 'city-ref'})

    assert response.status_code == 502
    assert 'error' in response.json()


@DEMO
def test_checkout_form_asks_for_branch(person):
    form = CheckoutForm(customer=person)

    assert 'delivery_warehouse' in form.fields
    assert 'delivery_address' not in form.fields


@DEMO
def test_branch_is_required(person, make_part, checkout_data):
    data = with_references(
        {**checkout_data, 'delivery_method': 'courier', 'delivery_city': 'м. Київ', 'delivery_city_ref': 'demo-kyiv'}
    )

    with pytest.raises(CheckoutError) as error:
        place_order(person, {make_part('WH-1').pk: 1}, **data)

    assert error.value.messages == ['Select a delivery branch.']


@DEMO
def test_branch_is_saved(person, make_part, checkout_data):
    data = with_references(
        {
            **checkout_data,
            'delivery_method': 'courier',
            'delivery_city': 'м. Київ',
            'delivery_city_ref': 'demo-kyiv',
            'delivery_warehouse': 'Відділення №3',
            'delivery_warehouse_ref': 'demo-kyiv-3',
        }
    )

    order = place_order(person, {make_part('WH-2').pk: 1}, **data)

    assert (order.delivery_warehouse, order.delivery_warehouse_ref) == ('Відділення №3', 'demo-kyiv-3')
    assert order.delivery_address == ''
