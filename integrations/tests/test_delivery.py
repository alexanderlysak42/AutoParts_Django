import io
import json
import urllib.error
from decimal import Decimal
from unittest import mock

import pytest
from django.core.cache import cache
from django.test import override_settings

from integrations import delivery

NP_SETTINGS = {
    'DELIVERY_PROVIDER': 'integrations.delivery.NovaPoshtaProvider',
    'NOVA_POSHTA_API_KEY': 'test-key',
    'NOVA_POSHTA_SENDER_CITY_REF': 'sender-ref',
}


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


def fake_urlopen(payload):
    return mock.patch(
        'integrations.delivery.urllib.request.urlopen',
        return_value=FakeResponse(json.dumps(payload).encode()),
    )


@override_settings(**NP_SETTINGS)
def test_calculate_parses_cost():
    with fake_urlopen({'success': True, 'data': [{'Cost': 85}], 'errors': []}) as urlopen:
        cost = delivery.quote('city-ref', Decimal('2.5'), Decimal('1200.00'))

    assert cost == Decimal('85.00')
    body = json.loads(urlopen.call_args.args[0].data)
    assert body['apiKey'] == 'test-key'
    assert body['calledMethod'] == 'getDocumentPrice'
    assert body['methodProperties']['CitySender'] == 'sender-ref'
    assert body['methodProperties']['CityRecipient'] == 'city-ref'
    assert body['methodProperties']['Weight'] == '2.500'
    assert body['methodProperties']['Cost'] == '1200'


@override_settings(**NP_SETTINGS)
def test_quote_is_cached():
    with fake_urlopen({'success': True, 'data': [{'Cost': 85}], 'errors': []}) as urlopen:
        delivery.quote('city-ref', Decimal('1'), Decimal('500'))
        delivery.quote('city-ref', Decimal('1'), Decimal('500'))

    assert urlopen.call_count == 1


@override_settings(**NP_SETTINGS)
def test_minimum_weight():
    with fake_urlopen({'success': True, 'data': [{'Cost': 60}], 'errors': []}) as urlopen:
        delivery.quote('city-ref', Decimal('0'), Decimal('500'))

    assert json.loads(urlopen.call_args.args[0].data)['methodProperties']['Weight'] == '0.100'


@override_settings(**NP_SETTINGS)
def test_api_error_raises_delivery_error():
    with fake_urlopen({'success': False, 'data': [], 'errors': ['City not found']}):
        with pytest.raises(delivery.DeliveryError, match='City not found'):
            delivery.quote('bad', Decimal('1'), Decimal('500'))


@override_settings(**NP_SETTINGS)
def test_unexpected_response_raises_delivery_error():
    with fake_urlopen({'success': True, 'data': [], 'errors': []}):
        with pytest.raises(delivery.DeliveryError):
            delivery.quote('city-ref', Decimal('1'), Decimal('500'))


@override_settings(**NP_SETTINGS)
def test_network_error_raises_delivery_error():
    with mock.patch('integrations.delivery.urllib.request.urlopen', side_effect=urllib.error.URLError('timeout')):
        with pytest.raises(delivery.DeliveryError):
            delivery.quote('city-ref', Decimal('1'), Decimal('500'))


@override_settings(**NP_SETTINGS)
def test_search_cities():
    payload = {
        'success': True,
        'data': [{'Addresses': [{'Present': 'м. Запоріжжя, Запорізька обл.', 'DeliveryCity': 'zp-ref'}]}],
        'errors': [],
    }
    with fake_urlopen(payload):
        cities = delivery.search_cities('Запор')

    assert cities == [delivery.City(ref='zp-ref', name='м. Запоріжжя, Запорізька обл.')]


def test_short_query_is_not_sent():
    assert delivery.search_cities(' з ') == []


@override_settings(DELIVERY_PROVIDER='integrations.delivery.NovaPoshtaProvider', NOVA_POSHTA_API_KEY='')
def test_missing_api_key():
    with pytest.raises(delivery.DeliveryError):
        delivery.get_provider()


@override_settings(**{**NP_SETTINGS, 'NOVA_POSHTA_SENDER_CITY_REF': ''})
def test_missing_sender_city():
    with pytest.raises(delivery.DeliveryError):
        delivery.quote('city-ref', Decimal('1'), Decimal('500'))


@override_settings(DELIVERY_COST=Decimal('150.00'))
def test_flat_rate_is_default():
    assert not delivery.provider_requires_city()
    assert delivery.quote('', Decimal('1'), Decimal('500')) == Decimal('150.00')
