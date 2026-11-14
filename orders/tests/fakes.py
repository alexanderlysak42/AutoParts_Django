from decimal import Decimal

from integrations.delivery import DeliveryError


class FixedProvider:
    requires_city = True
    cacheable = False
    calls = []

    def search_cities(self, query):
        return []

    def search_warehouses(self, city_ref, query):
        return []

    def calculate(self, city_ref, weight, declared_cost):
        FixedProvider.calls.append((city_ref, weight, declared_cost))
        return Decimal('99.00')


class BrokenProvider(FixedProvider):
    def calculate(self, city_ref, weight, declared_cost):
        raise DeliveryError('Delivery service is down')
