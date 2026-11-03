from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models import Sum

from catalog.models import Part
from customers.models import Customer
from warehouse.models import Stock, StockMovement

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fast_passwords(settings):
    settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']


def seed(*args):
    output = StringIO()
    call_command('seed_demo', *args, stdout=output)
    return output.getvalue()


def test_seed_creates_demo_data():
    output = seed()

    assert Part.objects.count() == 200
    assert Customer.objects.filter(type=Customer.Type.PERSON).count() == 18
    assert Customer.objects.filter(type=Customer.Type.COMPANY).count() == 5
    assert get_user_model().objects.get(email='warehouse@demo.ua').is_staff
    assert 'sales@demo.ua' in output
    total_moved = StockMovement.objects.aggregate(total=Sum('quantity'))['total']
    assert total_moved == Stock.objects.aggregate(total=Sum('quantity'))['total']


def test_second_run_does_not_duplicate():
    seed()

    output = seed()

    assert Part.objects.count() == 200
    assert '--reset' in output


def test_reset_recreates_same_data():
    seed()
    first = list(Part.objects.order_by('sku').values_list('sku', 'retail_price'))

    seed('--reset')

    assert list(Part.objects.order_by('sku').values_list('sku', 'retail_price')) == first
