from decimal import Decimal

import pytest
from django.db.models import Sum

from accounts import roles
from core.testing import make_staff, return_lines, ship
from orders.models import CustomerReturn, Order
from orders.services import StatusChangeError, change_order_status, create_return_request, review_return
from purchasing.models import Purchase, PurchaseItem, Supplier, SupplierReturn
from references.models import ReturnReason
from warehouse.models import LowStockNotification, Stock, StockMovement
from warehouse.services import WarehouseError, receive_customer_return, receive_purchase, ship_supplier_return

pytestmark = pytest.mark.django_db


@pytest.fixture
def keeper():
    return make_staff(roles.WAREHOUSE_KEEPER)


@pytest.fixture
def supplier():
    return Supplier.objects.create(name='Supplier', edrpou='87654321')


def placed_purchase(supplier, part, quantity, price, user):
    purchase = Purchase.objects.create(supplier=supplier, created_by=user, status=Purchase.Status.PLACED)
    PurchaseItem.objects.create(purchase=purchase, part=part, quantity_ordered=quantity, purchase_price=price)
    return purchase


def stock(part):
    return Stock.objects.get(part=part)


def test_receipt_with_shortfall_and_average_cost(make_part, supplier, keeper):
    part = make_part('A1', quantity=10)
    Stock.objects.filter(part=part).update(average_cost=Decimal('50.00'))
    purchase = placed_purchase(supplier, part, 10, Decimal('80.00'), keeper)
    item = purchase.items.get()

    receive_purchase(purchase, {item.pk: 6}, keeper)
    assert Purchase.objects.get(pk=purchase.pk).status == Purchase.Status.PARTIALLY_RECEIVED

    receive_purchase(purchase, {item.pk: 2}, keeper, close=True)

    purchase.refresh_from_db()
    item.refresh_from_db()
    current = stock(part)
    assert purchase.status == Purchase.Status.RECEIVED
    assert (item.quantity_received, item.quantity_ordered - item.quantity_received) == (8, 2)
    assert current.quantity == 18
    assert current.average_cost == Decimal('63.3333')
    assert list(StockMovement.objects.filter(purchase_item=item).values_list('quantity', flat=True)) == [2, 6]


def test_cannot_receive_more_than_ordered(make_part, supplier, keeper):
    purchase = placed_purchase(supplier, make_part('A1'), 3, Decimal('10.00'), keeper)

    with pytest.raises(WarehouseError):
        receive_purchase(purchase, {purchase.items.get().pk: 4}, keeper)


def test_draft_purchase_cannot_be_received(make_part, supplier, keeper):
    purchase = placed_purchase(supplier, make_part('A1'), 3, Decimal('10.00'), keeper)
    Purchase.objects.filter(pk=purchase.pk).update(status=Purchase.Status.DRAFT)

    with pytest.raises(WarehouseError):
        receive_purchase(purchase, {purchase.items.get().pk: 1}, keeper)


def test_shipment_writes_off_reserve_and_sets_cost(make_order, person, make_part, manager):
    part = make_part('A1', quantity=5)
    Stock.objects.filter(part=part).update(average_cost=Decimal('70.5050'))
    order = make_order(person, {part.pk: 2})

    ship(order, manager)

    current = stock(part)
    item = order.items.get()
    assert (current.quantity, current.reserved) == (3, 0)
    assert item.unit_cost == Decimal('70.51')
    assert StockMovement.objects.get(order_item=item).quantity == -2


def test_cancel_after_shipment_is_impossible(make_order, person, make_part, manager):
    order = ship(make_order(person, {make_part('A1').pk: 1}), manager)

    with pytest.raises(StatusChangeError):
        change_order_status(order, Order.Status.CANCELLED, manager, 'Late')


def test_low_stock_notification_created_once(make_order, person, make_part, manager, supplier, keeper):
    part = make_part('A1', quantity=5)
    Stock.objects.filter(part=part).update(min_quantity=4)
    ship(make_order(person, {part.pk: 2}), manager)
    ship(make_order(person, {part.pk: 1}), manager)

    assert LowStockNotification.objects.filter(part=part, is_read=False).count() == 1

    purchase = placed_purchase(supplier, part, 5, Decimal('10.00'), keeper)
    receive_purchase(purchase, {purchase.items.get().pk: 5}, keeper)

    assert not LowStockNotification.objects.filter(part=part, is_read=False).exists()


def test_customer_return_to_stock_and_defective(make_order, company, make_part, manager, keeper):
    part = make_part('A1', quantity=5)
    order = ship(make_order(company, {part.pk: 3}), manager)
    item = order.items.get()
    good, defective = create_return_request(company, order, return_lines({item.pk: (1, 'defect')})) + list(
        create_return_request(company, order, return_lines({item.pk: (1, 'defect')}))
    )
    for customer_return in (good, defective):
        review_return(customer_return, True, manager)

    receive_customer_return(good, keeper)
    receive_customer_return(defective, keeper, is_defective=True)

    assert stock(part).quantity == 3
    defective.refresh_from_db()
    assert (defective.status, defective.is_defective) == (CustomerReturn.Status.RECEIVED, True)
    with pytest.raises(WarehouseError):
        receive_customer_return(good, keeper)


def test_requested_return_cannot_be_received(make_order, company, make_part, manager, keeper):
    order = ship(make_order(company, {make_part('A1').pk: 1}), manager)
    customer_return = create_return_request(company, order, return_lines({order.items.get().pk: (1, 'defect')}))[0]

    with pytest.raises(WarehouseError):
        receive_customer_return(customer_return, keeper)


def test_supplier_return_needs_free_stock(make_part, supplier, keeper, make_order, person):
    part = make_part('A1', quantity=0)
    purchase = placed_purchase(supplier, part, 2, Decimal('10.00'), keeper)
    item = purchase.items.get()
    receive_purchase(purchase, {item.pk: 2}, keeper)
    make_order(person, {part.pk: 2})
    supplier_return = SupplierReturn.objects.create(
        purchase_item=item, quantity=1, reason=ReturnReason.objects.get(code='defect'), amount=Decimal('10.00')
    )

    with pytest.raises(WarehouseError):
        ship_supplier_return(supplier_return, keeper)


def test_full_cycle_balances(make_part, supplier, keeper, make_order, company, manager):
    part = make_part('A1', quantity=0)
    purchase = placed_purchase(supplier, part, 10, Decimal('40.00'), keeper)
    item = purchase.items.get()
    receive_purchase(purchase, {item.pk: 10}, keeper)
    order = ship(make_order(company, {part.pk: 4}), manager)
    customer_return = create_return_request(company, order, return_lines({order.items.get().pk: (1, 'wrong_part')}))[0]
    review_return(customer_return, True, manager)
    receive_customer_return(customer_return, keeper)
    supplier_return = SupplierReturn.objects.create(
        purchase_item=item, quantity=2, reason=ReturnReason.objects.get(code='defect'), amount=Decimal('80.00')
    )
    ship_supplier_return(supplier_return, keeper)

    current = stock(part)
    moved = StockMovement.objects.filter(part=part).aggregate(total=Sum('quantity'))['total']
    assert current.quantity == 10 - 4 + 1 - 2 == moved
    assert set(StockMovement.objects.filter(part=part).values_list('movement_type', flat=True)) == {
        'receipt',
        'shipment',
        'customer_return',
        'supplier_return',
    }
