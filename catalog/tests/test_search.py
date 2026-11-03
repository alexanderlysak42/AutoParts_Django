import pytest

from catalog.models import Part
from catalog.services.search import search_parts

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def parts():
    Part.objects.create(sku='OC90', name='Oil filter', manufacturer='MAHLE', retail_price='245.50')
    Part.objects.create(sku='OC-901', name='Oil filter long', manufacturer='MAHLE', retail_price='300.00')
    Part.objects.create(sku='0 986 452 041', name='Air filter', manufacturer='Bosch', retail_price='180.00')
    Part.objects.create(sku='BP-1', name='Brake pads front', manufacturer='Brembo', retail_price='900.00')
    Part.objects.create(sku='OLD-1', name='Oil pump', manufacturer='Febi', retail_price='10.00', is_active=False)


def skus(query):
    return [part.sku for part in search_parts(Part.objects.filter(is_active=True), query)]


@pytest.mark.parametrize('query', ['OC-90', 'oc 90', 'oc90', 'OC.90', ' Oc-9.0 '])
def test_sku_is_normalized(query):
    assert skus(query)[:2] == ['OC90', 'OC-901']


def test_exact_sku_first():
    assert skus('OC901')[0] == 'OC-901'


def test_partial_sku():
    assert skus('0986')[0] == '0 986 452 041'


def test_search_by_name_word():
    assert set(skus('filter')) == {'OC90', 'OC-901', '0 986 452 041'}


def test_search_by_part_of_word():
    assert skus('brak') == ['BP-1']


def test_search_by_manufacturer():
    assert set(skus('mahle')) == {'OC90', 'OC-901'}


def test_inactive_parts_are_not_found():
    assert skus('pump') == []


def test_empty_query_returns_all():
    assert len(skus('  ')) == 4
