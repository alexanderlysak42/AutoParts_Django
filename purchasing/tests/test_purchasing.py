from decimal import Decimal

import pytest
from django.urls import reverse

from accounts import roles
from core.testing import make_staff
from purchasing.models import Purchase, PurchaseItem, Supplier, SupplierOffer
from purchasing.services import compare_offers, create_shortage_purchases, shortage_queryset
from warehouse.models import Stock

pytestmark = pytest.mark.django_db


@pytest.fixture
def suppliers():
    return (
        Supplier.objects.create(name='Alpha', edrpou='11111111'),
        Supplier.objects.create(name='Beta', edrpou='22222222'),
        Supplier.objects.create(name='Gamma', edrpou='33333333', is_active=False),
    )


@pytest.fixture
def buyer():
    return make_staff(roles.PURCHASING_MANAGER)


def offer(supplier, part, price):
    return SupplierOffer.objects.create(supplier=supplier, part=part, purchase_price=Decimal(price))


def test_compare_offers_marks_best_active(make_part, suppliers):
    part = make_part('A1')
    alpha, beta, gamma = suppliers
    offer(alpha, part, '90.00')
    offer(beta, part, '80.00')
    offer(gamma, part, '10.00')

    offers = compare_offers(part)

    assert [(item.supplier, item.is_best) for item in offers] == [(beta, True), (alpha, False)]


def test_shortage_purchases_grouped_by_best_supplier(make_part, suppliers, buyer):
    alpha, beta, _gamma = suppliers
    first, second, third, enough = (
        make_part('A1', quantity=1),
        make_part('B2', quantity=0),
        make_part('C3'),
        make_part('D4'),
    )
    Stock.objects.filter(part__in=[first, second, third, enough]).update(min_quantity=3)
    Stock.objects.filter(part=enough).update(quantity=5)
    offer(alpha, first, '10.00')
    offer(beta, first, '12.00')
    offer(beta, second, '20.00')

    purchases, skipped = create_shortage_purchases(list(shortage_queryset()), buyer)

    lines = {
        (item.purchase.supplier.name, item.part.sku, item.quantity_ordered, item.purchase_price)
        for item in PurchaseItem.objects.select_related('purchase__supplier', 'part')
    }
    assert lines == {('Alpha', 'A1', 5, Decimal('10.00')), ('Beta', 'B2', 6, Decimal('20.00'))}
    assert {purchase.status for purchase in purchases} == {Purchase.Status.DRAFT}
    assert skipped == []
    assert Purchase.objects.get(supplier=alpha).total == Decimal('50.00')


def test_part_without_offers_is_skipped(make_part, buyer):
    part = make_part('A1', quantity=0)
    Stock.objects.filter(part=part).update(min_quantity=2)

    purchases, skipped = create_shortage_purchases(list(shortage_queryset()), buyer)

    assert (purchases, skipped) == ([], [part])


def inline_data(**rows):
    data = {
        'items-TOTAL_FORMS': '1',
        'items-INITIAL_FORMS': '0',
        'items-MIN_NUM_FORMS': '0',
        'items-MAX_NUM_FORMS': '1000',
        'payments-TOTAL_FORMS': '0',
        'payments-INITIAL_FORMS': '0',
        'payments-MIN_NUM_FORMS': '0',
        'payments-MAX_NUM_FORMS': '1000',
    }
    data.update(rows)
    return data


def test_price_is_taken_from_offer(client, make_part, suppliers, buyer):
    client.force_login(buyer)
    alpha = suppliers[0]
    part = make_part('A1')
    offer(alpha, part, '33.50')

    response = client.post(
        reverse('admin:purchasing_purchase_add'),
        inline_data(
            **{
                'supplier': alpha.pk,
                'purchase_date': '2026-11-09',
                'items-0-part': part.pk,
                'items-0-quantity_ordered': '3',
                'items-0-purchase_price': '',
            }
        ),
    )

    assert response.status_code == 302, response.context['errors'] if response.context else ''
    purchase = Purchase.objects.get()
    assert purchase.items.get().purchase_price == Decimal('33.50')
    assert purchase.total == Decimal('100.50')


def test_missing_offer_needs_price(client, make_part, suppliers, buyer):
    client.force_login(buyer)

    response = client.post(
        reverse('admin:purchasing_purchase_add'),
        inline_data(
            **{
                'supplier': suppliers[0].pk,
                'purchase_date': '2026-11-09',
                'items-0-part': make_part('A1').pk,
                'items-0-quantity_ordered': '3',
                'items-0-purchase_price': '',
            }
        ),
    )

    assert response.status_code == 200
    assert not Purchase.objects.exists()


def test_receive_page_for_keeper_only(client, make_part, suppliers, buyer):
    purchase = Purchase.objects.create(supplier=suppliers[0], created_by=buyer, status=Purchase.Status.PLACED)
    item = PurchaseItem.objects.create(
        purchase=purchase, part=make_part('A1', quantity=0), quantity_ordered=4, purchase_price=Decimal('5.00')
    )
    url = reverse('admin:purchasing_purchase_receive', args=[purchase.pk])

    client.force_login(buyer)
    assert client.get(url).status_code == 403

    client.force_login(make_staff(roles.WAREHOUSE_KEEPER))
    response = client.post(url, {f'received_{item.pk}': '4'})

    assert response.status_code == 302
    assert Stock.objects.get(part=item.part).quantity == 4


def test_shortage_action_from_stock_list(client, make_part, suppliers, buyer):
    part = make_part('A1', quantity=0)
    Stock.objects.filter(part=part).update(min_quantity=2)
    offer(suppliers[0], part, '7.00')
    client.force_login(buyer)

    client.post(
        reverse('admin:warehouse_stock_changelist'),
        {'action': 'create_purchase', '_selected_action': [Stock.objects.get(part=part).pk]},
    )

    assert PurchaseItem.objects.get().quantity_ordered == 4


def test_price_comparison_on_part_page(admin_client, make_part, suppliers):
    part = make_part('A1')
    offer(suppliers[0], part, '9.00')

    response = admin_client.get(reverse('admin:catalog_part_change', args=[part.pk]))

    assert 'Best price' in response.content.decode()
