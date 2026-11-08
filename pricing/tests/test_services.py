from decimal import Decimal

import pytest

from accounts.models import User
from catalog.models import Part
from customers.models import Customer
from pricing.models import PriceGroup, WholesalePrice
from pricing.services import annotate_sale_price, get_price_group, get_sale_price

pytestmark = pytest.mark.django_db


@pytest.fixture
def part():
    return Part.objects.create(sku='OC90', name='Oil filter', manufacturer='MAHLE', retail_price=Decimal('245.50'))


@pytest.fixture
def group():
    return PriceGroup.objects.create(name='Wholesale', discount_percent=Decimal('12.50'))


def make_customer(customer_type=Customer.Type.COMPANY, price_group=None, email='client@example.com'):
    user = User.objects.create_user(email, 'Pass-12345')
    extra = {}
    if customer_type == Customer.Type.COMPANY:
        extra = {'company_name': 'Company', 'edrpou': '12345678', 'contact_person': 'Ivan'}
    return Customer.objects.create(user=user, type=customer_type, price_group=price_group, **extra)


def test_retail_price_without_customer(part):
    assert get_sale_price(part) == Decimal('245.50')


def test_company_without_price_group_gets_retail(part):
    assert get_sale_price(part, make_customer()) == Decimal('245.50')


def test_person_with_price_group_gets_retail(part, group):
    customer = make_customer(Customer.Type.PERSON)
    customer.price_group = group

    assert get_price_group(customer) is None
    assert get_sale_price(part, customer) == Decimal('245.50')


def test_group_discount_is_applied_and_rounded(part, group):
    assert get_sale_price(part, make_customer(price_group=group)) == Decimal('214.81')


def test_wholesale_price_wins_over_discount(part, group):
    WholesalePrice.objects.create(part=part, price_group=group, price=Decimal('199.00'))

    assert get_sale_price(part, make_customer(price_group=group)) == Decimal('199.00')


@pytest.mark.parametrize('discount', ['0', '3.33', '12.50', '33.33', '99.99', '100'])
def test_annotation_matches_function(group, discount):
    group.discount_percent = Decimal(discount)
    group.save()
    prices = ['0.01', '0.05', '1.15', '19.99', '245.50', '1234.57', '99999.99']
    parts = [
        Part.objects.create(sku=f'P{number}', name=f'Part {number}', manufacturer='Bosch', retail_price=Decimal(price))
        for number, price in enumerate(prices)
    ]
    WholesalePrice.objects.create(part=parts[0], price_group=group, price=Decimal('0.00'))
    WholesalePrice.objects.create(part=parts[3], price_group=group, price=Decimal('15.00'))
    customers = [None, make_customer(Customer.Type.PERSON, email='p@example.com'), make_customer(price_group=group)]

    for customer in customers:
        annotated = {part.pk: part.sale_price for part in annotate_sale_price(Part.objects.all(), customer)}
        for part in parts:
            assert annotated[part.pk] == get_sale_price(part, customer)


def test_annotation_is_one_query(part, group, django_assert_num_queries):
    customer = make_customer(price_group=group)

    with django_assert_num_queries(1):
        list(annotate_sale_price(Part.objects.all(), customer))
