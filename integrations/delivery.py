import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.utils.module_loading import import_string
from django.utils.translation import gettext as _

CENT = Decimal('0.01')
MIN_WEIGHT = Decimal('0.1')


class DeliveryError(Exception):
    pass


@dataclass(frozen=True)
class City:
    ref: str
    name: str


class FlatRateProvider:
    requires_city = False
    cacheable = False

    def search_cities(self, query):
        return []

    def calculate(self, city_ref, weight, declared_cost):
        return settings.DELIVERY_COST


class NovaPoshtaProvider:
    requires_city = True
    cacheable = True

    def __init__(self):
        if not settings.NOVA_POSHTA_API_KEY:
            raise DeliveryError(_('The delivery service is not configured.'))
        self.api_key = settings.NOVA_POSHTA_API_KEY
        self.sender_city_ref = settings.NOVA_POSHTA_SENDER_CITY_REF

    def call(self, model_name, method, properties):
        payload = {
            'apiKey': self.api_key,
            'modelName': model_name,
            'calledMethod': method,
            'methodProperties': properties,
        }
        request = urllib.request.Request(
            settings.NOVA_POSHTA_API_URL,
            data=json.dumps(payload).encode(),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=settings.DELIVERY_API_TIMEOUT) as response:
                body = json.load(response)
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            raise DeliveryError(_('The delivery service is temporarily unavailable. Try again later.')) from error
        if not body.get('success'):
            errors = '; '.join(body.get('errors') or [_('unknown error')])
            raise DeliveryError(_('The delivery service returned an error: %(errors)s') % {'errors': errors})
        return body.get('data') or []

    def search_cities(self, query):
        data = self.call('Address', 'searchSettlements', {'CityName': query, 'Limit': '10', 'Page': '1'})
        addresses = data[0].get('Addresses', []) if data else []
        return [City(ref=item['DeliveryCity'], name=item['Present']) for item in addresses if item.get('DeliveryCity')]

    def calculate(self, city_ref, weight, declared_cost):
        if not self.sender_city_ref:
            raise DeliveryError(_('The delivery service is not configured.'))
        data = self.call(
            'InternetDocument',
            'getDocumentPrice',
            {
                'CitySender': self.sender_city_ref,
                'CityRecipient': city_ref,
                'Weight': str(weight),
                'ServiceType': settings.NOVA_POSHTA_SERVICE_TYPE,
                'Cost': str(declared_cost.quantize(Decimal('1'), rounding=ROUND_HALF_UP)),
                'CargoType': 'Cargo',
                'SeatsAmount': '1',
            },
        )
        try:
            return Decimal(str(data[0]['Cost'])).quantize(CENT, rounding=ROUND_HALF_UP)
        except (IndexError, KeyError, TypeError, InvalidOperation) as error:
            raise DeliveryError(_('The delivery service returned an unexpected response.')) from error


def get_provider():
    return import_string(settings.DELIVERY_PROVIDER)()


def provider_requires_city():
    return getattr(import_string(settings.DELIVERY_PROVIDER), 'requires_city', False)


def search_cities(query):
    query = query.strip()
    if len(query) < 2:
        return []
    key = f'delivery:cities:{settings.DELIVERY_PROVIDER}:{query.lower()}'
    cities = cache.get(key)
    if cities is None:
        cities = get_provider().search_cities(query)
        cache.set(key, cities, settings.DELIVERY_QUOTE_TTL)
    return cities


def quote(city_ref, weight, declared_cost):
    weight = max(weight, MIN_WEIGHT).quantize(Decimal('0.001'))
    provider = get_provider()
    if not getattr(provider, 'cacheable', False):
        return provider.calculate(city_ref, weight, declared_cost)
    key = f'delivery:quote:{settings.DELIVERY_PROVIDER}:{city_ref}:{weight}:{declared_cost.quantize(Decimal("1"))}'
    cost = cache.get(key)
    if cost is None:
        cost = provider.calculate(city_ref, weight, declared_cost)
        cache.set(key, cost, settings.DELIVERY_QUOTE_TTL)
    return cost
