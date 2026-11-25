from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from catalog.models import Part
from core.testing import CHECKOUT_DATA, PASSWORD, seed_references, with_references
from customers.models import Customer
from customers.services import register_customer
from finance.models import CustomerPayment
from orders.services import place_order
from pricing.models import PriceGroup
from warehouse.models import Stock


@pytest.fixture(autouse=True)
def isolated_providers(settings):
    settings.DELIVERY_PROVIDER = 'integrations.delivery.FlatRateProvider'
    settings.PAYMENT_PROVIDER = 'integrations.payments.StubPaymentProvider'


@pytest.fixture(autouse=True)
def reference_data(request):
    marker = request.node.get_closest_marker('django_db')
    if marker and marker.kwargs.get('transaction'):
        request.getfixturevalue('transactional_db')
        seed_references()


@pytest.fixture
def make_part():
    def make(sku, price='100.00', quantity=10, is_active=True):
        part = Part.objects.create(
            sku=sku, name=f'Part {sku}', manufacturer='Bosch', retail_price=Decimal(price), is_active=is_active
        )
        Stock.objects.create(part=part, quantity=quantity)
        return part

    return make


@pytest.fixture
def person():
    user = register_customer(
        email='person@example.com', password=PASSWORD, customer_type=Customer.Type.PERSON, first_name='Ivan'
    )
    return user.customer


@pytest.fixture
def company():
    group = PriceGroup.objects.create(name='Wholesale', discount_percent=Decimal('10'))
    user = register_customer(
        email='company@example.com',
        password=PASSWORD,
        customer_type=Customer.Type.COMPANY,
        company_name='Company',
        edrpou='12345678',
        contact_person='Petro',
    )
    Customer.objects.filter(user=user).update(price_group=group, credit_limit=Decimal('1000.00'))
    return Customer.objects.select_related('price_group').get(user=user)


@pytest.fixture
def person_client(client, person):
    client.force_login(person.user)
    return client


@pytest.fixture
def checkout_data():
    return dict(CHECKOUT_DATA)


@pytest.fixture
def make_order(checkout_data):
    def make(customer, items, **overrides):
        return place_order(customer, items, **with_references({**checkout_data, **overrides}))

    return make


@pytest.fixture
def manager():
    return get_user_model().objects.create_user('manager@example.com', PASSWORD, is_staff=True)


@pytest.fixture
def company_client(client, company):
    client.force_login(company.user)
    return client


@pytest.fixture
def customer_payment(person, make_part, make_order):
    order = make_order(person, {make_part('PAY-1').pk: 1})
    return CustomerPayment.objects.create(
        customer=person, order=order, amount=order.total, method=CustomerPayment.Method.CASH
    )
