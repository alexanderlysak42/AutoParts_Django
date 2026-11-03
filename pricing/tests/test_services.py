from decimal import Decimal

import pytest

from accounts.models import User
from catalog.models import Part
from customers.models import Customer
from pricing.models import PriceGroup, WholesalePrice
from pricing.services import get_sale_price

pytestmark = pytest.mark.django_db


@pytest.fixture
def part():
    return Part.objects.create(sku='OC90', name='Oil filter', manufacturer='MAHLE', retail_price=Decimal('245.50'))


@pytest.fixture
def group():
    return PriceGroup.objects.create(name='Wholesale', discount_percent=Decimal('12.50'))


def make_customer(price_group=None):
    user = User.objects.create_user('client@example.com', 'Pass-12345')
    return Customer.objects.create(user=user, type=Customer.Type.PERSON, price_group=price_group)


def test_retail_price_without_customer(part):
    assert get_sale_price(part) == Decimal('245.50')


def test_retail_price_without_price_group(part):
    assert get_sale_price(part, make_customer()) == Decimal('245.50')


def test_group_discount_is_applied_and_rounded(part, group):
    assert get_sale_price(part, make_customer(group)) == Decimal('214.81')


def test_wholesale_price_wins_over_discount(part, group):
    WholesalePrice.objects.create(part=part, price_group=group, price=Decimal('199.00'))

    assert get_sale_price(part, make_customer(group)) == Decimal('199.00')
