import pytest
from django.db import transaction

from catalog.models import Part
from warehouse.models import Stock
from warehouse.services import InsufficientStock, release, reserve

pytestmark = pytest.mark.django_db


@pytest.fixture
def stocks():
    result = []
    for number, quantity in enumerate([5, 2]):
        part = Part.objects.create(sku=f'P{number}', name=f'Part {number}', manufacturer='Bosch', retail_price=10)
        result.append(Stock.objects.create(part=part, quantity=quantity))
    return result


def state(stock):
    stock.refresh_from_db()
    return stock.quantity, stock.reserved, stock.available


def test_reserve_and_release(stocks):
    first, second = stocks

    with transaction.atomic():
        reserve({first.part_id: 3, second.part_id: 2})
    assert state(first) == (5, 3, 2)
    assert state(second) == (2, 2, 0)

    with transaction.atomic():
        release({first.part_id: 1, second.part_id: 2})
    assert state(first) == (5, 2, 3)
    assert state(second) == (2, 0, 2)


def test_reserve_shortage_changes_nothing(stocks):
    first, second = stocks

    with pytest.raises(InsufficientStock) as error, transaction.atomic():
        reserve({first.part_id: 1, second.part_id: 3})

    assert error.value.shortages == {second.part_id: 2}
    assert state(first) == (5, 0, 5)
    assert state(second) == (2, 0, 2)


def test_reserve_part_without_stock(stocks):
    part = Part.objects.create(sku='NO', name='No stock', manufacturer='Bosch', retail_price=10)

    with pytest.raises(InsufficientStock) as error, transaction.atomic():
        reserve({part.pk: 1})

    assert error.value.shortages == {part.pk: 0}


def test_release_never_goes_below_zero(stocks):
    first = stocks[0]
    with transaction.atomic():
        reserve({first.part_id: 1})
        release({first.part_id: 4})

    assert state(first) == (5, 0, 5)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('service', [reserve, release])
def test_services_require_transaction(stocks, service):
    with pytest.raises(RuntimeError):
        service({stocks[0].part_id: 1})
