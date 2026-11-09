from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models import Sum

from catalog.models import Part
from customers.models import Customer
from finance.models import CustomerPayment, CustomerRefund
from finance.services import get_overdue_orders
from orders.models import CustomerReturn, Order, OrderStatusChange
from orders.selectors import AWAITING_PAYMENT, NEEDS_PROCESSING, confirmation_check, queue_counts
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


def test_seed_creates_orders_through_services():
    seed()

    statuses = set(Order.objects.values_list('status', flat=True))
    assert {Order.Status.NEW, Order.Status.SHIPPED, Order.Status.COMPLETED, Order.Status.CANCELLED} <= statuses
    assert not Order.objects.filter(status_changes__isnull=True).exists()
    assert (
        OrderStatusChange.objects.filter(status=Order.Status.SHIPPED).count()
        == Order.objects.filter(status__in=Order.SHIPPED_STATUSES).count()
    )
    shipped = Order.objects.filter(status__in=Order.SHIPPED_STATUSES)
    assert not shipped.filter(waybill_number='').exists()
    assert CustomerPayment.objects.exists()
    assert CustomerReturn.objects.count() == 5
    assert CustomerReturn.objects.filter(status=CustomerReturn.Status.REJECTED).exclude(manager_comment='').count() == 1
    assert CustomerRefund.objects.filter(status=CustomerRefund.Status.PENDING).count() == 1
    assert not Order.objects.filter(status=Order.Status.CANCELLED, cancel_reason='').exists()
    companies = Customer.objects.filter(type=Customer.Type.COMPANY)
    assert any(get_overdue_orders(company) for company in companies)


def test_reset_recreates_orders():
    seed()
    first = Order.objects.count()

    seed('--reset')

    assert Order.objects.count() == first


def test_seed_covers_order_processing_scenario():
    seed()

    counts = queue_counts()
    assert counts[NEEDS_PROCESSING] >= 5
    assert counts[AWAITING_PAYMENT] >= 1
    assert Order.objects.filter(status=Order.Status.PAID).exists()
    over_limit = Order.objects.filter(customer__user__email='company2@demo.ua', status=Order.Status.NEW).last()
    assert not confirmation_check(over_limit).can_confirm
    assert Customer.objects.filter(type=Customer.Type.COMPANY, price_group__isnull=True).exists()


def test_seed_covers_purchasing_and_warehouse():
    from purchasing.models import Purchase, SupplierReturn

    seed()

    statuses = set(Purchase.objects.values_list('status', flat=True))
    assert {Purchase.Status.DRAFT, Purchase.Status.PLACED, Purchase.Status.RECEIVED} <= statuses
    assert StockMovement.objects.filter(movement_type=StockMovement.Type.SHIPMENT).exists()
    assert StockMovement.objects.filter(movement_type=StockMovement.Type.RECEIPT).exists()
    assert StockMovement.objects.filter(movement_type=StockMovement.Type.CUSTOMER_RETURN).exists()
    assert set(SupplierReturn.objects.values_list('status', flat=True)) == {'placed', 'shipped'}
    assert CustomerReturn.objects.filter(status=CustomerReturn.Status.APPROVED).exists()


def test_seed_covers_finance():
    from finance.models import SupplierPayment
    from finance.services import get_advance

    seed()

    assert SupplierPayment.objects.exists()
    assert CustomerRefund.objects.filter(status=CustomerRefund.Status.PAID).count() == 1
    assert CustomerRefund.objects.filter(status=CustomerRefund.Status.PENDING).count() == 1
    assert any(get_advance(company) > 0 for company in Customer.objects.filter(type=Customer.Type.COMPANY))
    assert Order.objects.filter(status=Order.Status.PAID).exists()
