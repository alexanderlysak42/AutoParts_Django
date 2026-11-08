import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from catalog.models import Part
from customers.models import Customer
from finance.models import CustomerPayment
from orders.models import Order, OrderItem
from pricing.models import PriceGroup, WholesalePrice
from purchasing.models import Purchase, PurchaseItem, Supplier, SupplierOffer
from warehouse.models import Stock, StockMovement

User = get_user_model()
pytestmark = pytest.mark.django_db


def assert_rejected(create):
    with pytest.raises(IntegrityError), transaction.atomic():
        create()


@pytest.fixture
def staff():
    return User.objects.create_user('staff@example.com', 'x')


@pytest.fixture
def part():
    return Part.objects.create(sku='oc-90.1', name='Oil filter', manufacturer='MAHLE', retail_price='245.50')


@pytest.fixture
def customer():
    user = User.objects.create_user('client@example.com', 'x')
    return Customer.objects.create(user=user, type=Customer.Type.PERSON)


@pytest.fixture
def supplier():
    return Supplier.objects.create(name='Auto Supply', edrpou='12345678')


@pytest.fixture
def order(customer):
    return Order.objects.create(customer=customer, payment_method_id='online', delivery_method_id='pickup')


@pytest.fixture
def purchase(supplier, staff):
    return Purchase.objects.create(supplier=supplier, created_by=staff)


def test_duplicate_sku(part):
    assert_rejected(lambda: Part.objects.create(sku='oc-90.1', name='Other', manufacturer='X', retail_price=1))


def test_negative_retail_price():
    assert_rejected(lambda: Part.objects.create(sku='X1', name='X', manufacturer='X', retail_price=-1))


def test_order_item_zero_quantity(order, part):
    assert_rejected(lambda: OrderItem.objects.create(order=order, part=part, quantity=0, sale_price=100))


def test_duplicate_part_in_order(order, part):
    OrderItem.objects.create(order=order, part=part, quantity=1, sale_price=100)

    assert_rejected(lambda: OrderItem.objects.create(order=order, part=part, quantity=2, sale_price=100))


def test_negative_stock(part):
    assert_rejected(lambda: Stock.objects.create(part=part, quantity=-1))


def test_reserved_over_quantity(part):
    assert_rejected(lambda: Stock.objects.create(part=part, quantity=2, reserved=3))


def test_negative_reserved(part):
    assert_rejected(lambda: Stock.objects.create(part=part, quantity=2, reserved=-1))


def test_duplicate_supplier_offer(supplier, part):
    SupplierOffer.objects.create(supplier=supplier, part=part, purchase_price=100)

    assert_rejected(lambda: SupplierOffer.objects.create(supplier=supplier, part=part, purchase_price=90))


def test_company_without_edrpou():
    user = User.objects.create_user('office@example.com', 'x')

    assert_rejected(
        lambda: Customer.objects.create(user=user, type='company', company_name='ACME', contact_person='Petro')
    )


def test_negative_credit_limit():
    user = User.objects.create_user('office@example.com', 'x')

    assert_rejected(lambda: Customer.objects.create(user=user, type='person', credit_limit=-1))


def test_discount_over_100():
    assert_rejected(lambda: PriceGroup.objects.create(name='Bad', discount_percent=150))


def test_received_more_than_ordered(purchase, part):
    assert_rejected(
        lambda: PurchaseItem.objects.create(
            purchase=purchase, part=part, quantity_ordered=5, quantity_received=7, purchase_price=100
        )
    )


def test_supplier_edrpou_format():
    assert_rejected(lambda: Supplier.objects.create(name='Bad', edrpou='1234'))


def test_part_with_order_cannot_be_deleted(order, part):
    OrderItem.objects.create(order=order, part=part, quantity=1, sale_price=100)

    with pytest.raises(ProtectedError):
        part.delete()


def test_customer_with_order_cannot_be_deleted(order, customer):
    with pytest.raises(ProtectedError):
        customer.delete()


def test_zero_payment(customer):
    assert_rejected(lambda: CustomerPayment.objects.create(customer=customer, amount=0, method='cash'))


def test_duplicate_transaction_id_only_when_filled(customer):
    CustomerPayment.objects.create(customer=customer, amount=10, method='cash')
    CustomerPayment.objects.create(customer=customer, amount=10, method='cash')
    CustomerPayment.objects.create(customer=customer, amount=10, method='card', external_transaction_id='TX-1')

    assert_rejected(
        lambda: CustomerPayment.objects.create(
            customer=customer, amount=10, method='card', external_transaction_id='TX-1'
        )
    )


def test_movement_zero_quantity(part, staff):
    assert_rejected(
        lambda: StockMovement.objects.create(part=part, movement_type='adjustment', quantity=0, performed_by=staff)
    )


def test_movement_sign_must_match_type(part, staff, order):
    item = OrderItem.objects.create(order=order, part=part, quantity=1, sale_price=100)

    assert_rejected(
        lambda: StockMovement.objects.create(
            part=part, movement_type='shipment', quantity=1, order_item=item, performed_by=staff
        )
    )


def test_movement_document_must_match_type(part, staff):
    assert_rejected(
        lambda: StockMovement.objects.create(part=part, movement_type='receipt', quantity=5, performed_by=staff)
    )


def test_valid_data_is_saved(customer, supplier, purchase, order, part, staff):
    group = PriceGroup.objects.create(name='СТО', discount_percent=10)
    WholesalePrice.objects.create(part=part, price_group=group, price=200)
    SupplierOffer.objects.create(supplier=supplier, part=part, purchase_price=150)
    purchase_item = PurchaseItem.objects.create(
        purchase=purchase, part=part, quantity_ordered=10, quantity_received=10, purchase_price=150
    )
    order_item = OrderItem.objects.create(order=order, part=part, quantity=2, sale_price=245)
    Stock.objects.create(part=part, quantity=8, min_quantity=2, average_cost='150.0000')
    StockMovement.objects.create(
        part=part, movement_type='receipt', quantity=10, purchase_item=purchase_item, performed_by=staff
    )
    StockMovement.objects.create(
        part=part, movement_type='shipment', quantity=-2, order_item=order_item, performed_by=staff
    )
    CustomerPayment.objects.create(customer=customer, order=order, amount=490, method='card')

    assert part.sku_normalized == 'OC901'
    assert str(part) == 'oc-90.1 - Oil filter'
    assert order.number == f'З-{order.pk:06d}'
    assert purchase.number == f'ЗК-{purchase.pk:06d}'
    assert order_item.line_total == 490
    assert sum(part.stock_movements.values_list('quantity', flat=True)) == part.stock.quantity


@pytest.mark.parametrize(
    ('status', 'shipped'),
    [('shipped', False), ('completed', False), ('new', True), ('cancelled', True)],
)
def test_shipped_at_matches_status(customer, status, shipped):
    assert_rejected(
        lambda: Order.objects.create(
            customer=customer,
            payment_method_id='online',
            delivery_method_id='pickup',
            status=status,
            shipped_at=timezone.now() if shipped else None,
        )
    )
