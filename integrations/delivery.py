import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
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


@dataclass(frozen=True)
class Warehouse:
    ref: str
    name: str


@dataclass(frozen=True)
class Waybill:
    number: str
    ref: str
    cost: Decimal | None = None


def whole(value):
    return str(value.quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def parcel_weight(order):
    weight = sum((item.part.weight_kg * item.quantity for item in order.items.all()), Decimal('0'))
    return max(weight, MIN_WEIGHT).quantize(Decimal('0.001'))


def recipient_name(customer):
    if customer.type == customer.Type.COMPANY:
        parts = customer.contact_person.split()
        last_name, first_name, middle_name = (parts + ['', '', ''])[:3]
    else:
        last_name, first_name, middle_name = customer.user.last_name, customer.user.first_name, customer.middle_name
    if not last_name.strip() or not first_name.strip():
        raise DeliveryError(_('Enter the recipient last and first name in the customer profile.'))
    return last_name.strip(), first_name.strip(), middle_name.strip()


class FlatRateProvider:
    requires_city = False
    cacheable = False
    creates_waybills = False

    def search_cities(self, query):
        return []

    def search_warehouses(self, city_ref, query):
        return []

    def calculate(self, city_ref, weight, declared_cost):
        return settings.DELIVERY_COST


class DemoDeliveryProvider:
    requires_city = True
    cacheable = False
    creates_waybills = True
    CITIES = (
        City('demo-kyiv', 'м. Київ, Київська обл.'),
        City('demo-lviv', 'м. Львів, Львівська обл.'),
        City('demo-odesa', 'м. Одеса, Одеська обл.'),
        City('demo-zaporizhzhia', 'м. Запоріжжя, Запорізька обл.'),
    )

    def search_cities(self, query):
        query = query.lower()
        return [city for city in self.CITIES if query in city.name.lower()]

    def search_warehouses(self, city_ref, query):
        warehouses = [Warehouse(f'{city_ref}-{number}', f'Відділення №{number}') for number in range(1, 11)]
        return [item for item in warehouses if query.lower() in item.name.lower()]

    def calculate(self, city_ref, weight, declared_cost):
        return (Decimal('70.00') + Decimal('15.00') * weight).quantize(CENT, rounding=ROUND_HALF_UP)

    def create_waybill(self, order, cash_on_delivery):
        recipient_name(order.customer)
        return Waybill(
            number=str(20450000000000 + order.pk),
            ref=f'demo-{order.pk}',
            cost=self.calculate(order.delivery_city_ref, parcel_weight(order), order.total),
        )


class NovaPoshtaProvider:
    requires_city = True
    cacheable = True
    creates_waybills = True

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

    def search_warehouses(self, city_ref, query):
        data = self.call(
            'Address',
            'getWarehouses',
            {'CityRef': city_ref, 'FindByString': query, 'Limit': '50', 'Page': '1'},
        )
        return [Warehouse(ref=item['Ref'], name=item['Description']) for item in data if item.get('Ref')]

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
                'Cost': whole(declared_cost),
                'CargoType': 'Cargo',
                'SeatsAmount': '1',
            },
        )
        try:
            return Decimal(str(data[0]['Cost'])).quantize(CENT, rounding=ROUND_HALF_UP)
        except (IndexError, KeyError, TypeError, InvalidOperation) as error:
            raise DeliveryError(_('The delivery service returned an unexpected response.')) from error

    def sender(self):
        values = {
            'CitySender': self.sender_city_ref,
            'Sender': settings.NOVA_POSHTA_SENDER_REF,
            'SenderAddress': settings.NOVA_POSHTA_SENDER_ADDRESS_REF,
            'ContactSender': settings.NOVA_POSHTA_SENDER_CONTACT_REF,
            'SendersPhone': settings.NOVA_POSHTA_SENDER_PHONE.lstrip('+'),
        }
        if not all(values.values()):
            raise DeliveryError(_('The sender details for waybills are not configured.'))
        return values

    def create_recipient(self, order):
        last_name, first_name, middle_name = recipient_name(order.customer)
        data = self.call(
            'Counterparty',
            'save',
            {
                'CounterpartyType': 'PrivatePerson',
                'CounterpartyProperty': 'Recipient',
                'LastName': last_name,
                'FirstName': first_name,
                'MiddleName': middle_name,
                'Phone': order.contact_phone.lstrip('+'),
            },
        )
        try:
            return data[0]['Ref'], data[0]['ContactPerson']['data'][0]['Ref']
        except (IndexError, KeyError, TypeError) as error:
            raise DeliveryError(_('The delivery service returned an unexpected response.')) from error

    def create_waybill(self, order, cash_on_delivery):
        sender = self.sender()
        recipient_ref, contact_ref = self.create_recipient(order)
        properties = {
            **sender,
            'PayerType': settings.NOVA_POSHTA_PAYER_TYPE,
            'PaymentMethod': settings.NOVA_POSHTA_PAYMENT_METHOD,
            'DateTime': timezone.localdate().strftime('%d.%m.%Y'),
            'CargoType': 'Cargo',
            'Weight': str(parcel_weight(order)),
            'ServiceType': settings.NOVA_POSHTA_SERVICE_TYPE,
            'SeatsAmount': '1',
            'Description': settings.NOVA_POSHTA_CARGO_DESCRIPTION,
            'Cost': whole(order.total),
            'CityRecipient': order.delivery_city_ref,
            'Recipient': recipient_ref,
            'RecipientAddress': order.delivery_warehouse_ref,
            'ContactRecipient': contact_ref,
            'RecipientsPhone': order.contact_phone.lstrip('+'),
        }
        if cash_on_delivery > 0:
            properties['AfterpaymentOnGoodsCost'] = whole(cash_on_delivery)
        data = self.call('InternetDocument', 'save', properties)
        try:
            item = data[0]
            cost = item.get('CostOnSite')
            return Waybill(
                number=str(item['IntDocNumber']),
                ref=item['Ref'],
                cost=Decimal(str(cost)).quantize(CENT) if cost is not None else None,
            )
        except (IndexError, KeyError, TypeError, InvalidOperation) as error:
            raise DeliveryError(_('The delivery service returned an unexpected response.')) from error


def get_provider():
    return import_string(settings.DELIVERY_PROVIDER)()


def provider_class():
    return import_string(settings.DELIVERY_PROVIDER)


def provider_requires_city():
    return getattr(provider_class(), 'requires_city', False)


def provider_creates_waybills():
    return getattr(provider_class(), 'creates_waybills', False)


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


def search_warehouses(city_ref, query=''):
    city_ref = city_ref.strip()
    if not city_ref:
        return []
    query = query.strip()
    key = f'delivery:warehouses:{settings.DELIVERY_PROVIDER}:{city_ref}:{query.lower()}'
    warehouses = cache.get(key)
    if warehouses is None:
        warehouses = get_provider().search_warehouses(city_ref, query)
        cache.set(key, warehouses, settings.DELIVERY_QUOTE_TTL)
    return warehouses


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
