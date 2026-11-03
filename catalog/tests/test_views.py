from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.models import User
from catalog.models import Part
from customers.models import Customer
from pricing.models import PriceGroup, WholesalePrice
from warehouse.models import Stock

pytestmark = pytest.mark.django_db


def make_part(sku, name='Part', manufacturer='Bosch', price='100.00', quantity=0, **extra):
    part = Part.objects.create(sku=sku, name=name, manufacturer=manufacturer, retail_price=Decimal(price), **extra)
    Stock.objects.create(part=part, quantity=quantity)
    return part


@pytest.fixture
def group():
    return PriceGroup.objects.create(name='Partners', discount_percent=Decimal('10'))


@pytest.fixture
def company_client(client, group):
    user = User.objects.create_user('company@example.com', 'Pass-12345')
    Customer.objects.create(
        user=user,
        type=Customer.Type.COMPANY,
        company_name='Company',
        edrpou='12345678',
        contact_person='Ivan',
        price_group=group,
    )
    client.force_login(user)
    return client


def list_skus(client, **params):
    response = client.get(reverse('catalog:list'), params)
    return [part.sku for part in response.context['parts']]


def test_only_active_parts_are_listed(client):
    make_part('A1')
    make_part('B1', is_active=False)

    assert list_skus(client) == ['A1']


def test_pagination_keeps_filters(client):
    for number in range(30):
        make_part(f'P{number:02d}', name=f'Part {number:02d}', manufacturer='Bosch')
    make_part('X1', manufacturer='Valeo')

    response = client.get(reverse('catalog:list'), {'manufacturer': 'Bosch', 'page': 2})

    assert response.context['paginator'].count == 30
    assert len(response.context['parts']) == 6
    assert 'manufacturer=Bosch' in response.content.decode()


def test_filter_by_several_manufacturers(client):
    make_part('A1', manufacturer='Bosch')
    make_part('B1', manufacturer='Valeo')
    make_part('C1', manufacturer='Febi')

    assert set(list_skus(client, manufacturer=['Bosch', 'Febi'])) == {'A1', 'C1'}


def test_in_stock_filter(client):
    make_part('A1', quantity=3)
    make_part('B1', quantity=0)

    assert list_skus(client, in_stock='on') == ['A1']


def test_sort_by_price(client):
    make_part('A1', price='30')
    make_part('B1', price='10')
    make_part('C1', price='20')

    assert list_skus(client, sort='price') == ['B1', 'C1', 'A1']
    assert list_skus(client, sort='-price') == ['A1', 'C1', 'B1']


def test_unknown_sort_is_ignored(client):
    make_part('B1', name='Beta')
    make_part('A1', name='Alpha')

    response = client.get(reverse('catalog:list'), {'sort': 'drop table'})

    assert response.status_code == 200
    assert [part.sku for part in response.context['parts']] == ['A1', 'B1']


def test_search_by_sku_with_dashes(client):
    make_part('OC90', name='Oil filter')
    make_part('BP1', name='Brake pads')

    assert list_skus(client, q='oc-90') == ['OC90']


def test_company_sees_group_prices_and_sorts_by_them(company_client, group):
    cheap_retail = make_part('A1', price='100')
    make_part('B1', price='90')
    WholesalePrice.objects.create(part=cheap_retail, price_group=group, price=Decimal('50'))

    response = company_client.get(reverse('catalog:list'), {'sort': 'price'})

    assert [(part.sku, part.sale_price) for part in response.context['parts']] == [
        ('A1', Decimal('50.00')),
        ('B1', Decimal('81.00')),
    ]
    assert 'Partners' in response.content.decode()


def test_list_query_count_does_not_grow(client, django_assert_max_num_queries):
    for number in range(30):
        make_part(f'P{number:02d}')

    with django_assert_max_num_queries(8):
        client.get(reverse('catalog:list'))


def test_detail_shows_price_and_availability(client):
    part = make_part('OC-90', name='Oil filter', price='245.50', quantity=2)

    response = client.get(part.get_absolute_url())

    html = response.content.decode()
    assert response.status_code == 200
    assert 'Oil filter' in html
    assert '245.50' in html
    assert 'Few left' in html
    assert '2 pcs.' not in html


def test_detail_company_price(company_client):
    part = make_part('OC-90', price='200.00')

    response = company_client.get(part.get_absolute_url())

    assert response.context['part'].sale_price == Decimal('180.00')


def test_detail_wrong_slug_redirects(client):
    part = make_part('OC-90')

    response = client.get(reverse('catalog:detail', kwargs={'pk': part.pk, 'slug': 'wrong'}), {'q': 'oc'})

    assert response.status_code == 301
    assert response.url == f'{part.get_absolute_url()}?q=oc'
    assert part.get_absolute_url() == f'/catalog/{part.pk}/oc-90/'


def test_detail_inactive_part_is_404(client):
    part = make_part('OC-90', is_active=False)

    assert client.get(part.get_absolute_url()).status_code == 404


def test_staff_sees_exact_quantity(admin_client):
    part = make_part('OC-90', quantity=7)

    assert '7 pcs.' in admin_client.get(part.get_absolute_url()).content.decode()
