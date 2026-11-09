from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from accounts import roles
from core.testing import make_staff, ship
from customers.models import Customer
from finance.models import CustomerPayment, CustomerRefund, SupplierPayment
from finance.payments import PaymentError, pay_refund, register_customer_payment, register_supplier_payment
from finance.services import get_advance, get_customer_finance, get_payable, get_purchase_balance, get_receivable
from orders.models import Order
from orders.services import StatusChangeError, change_order_status
from purchasing.models import Purchase, PurchaseItem, Supplier, SupplierReturn
from references.models import ReturnReason
from warehouse.services import receive_purchase, ship_supplier_return

pytestmark = pytest.mark.django_db

CASH = CustomerPayment.Method.CASH
BANK = CustomerPayment.Method.BANK_TRANSFER


@pytest.fixture
def accountant():
    return make_staff(roles.ACCOUNTANT)


def test_payment_split_over_orders_and_advance(make_order, company, make_part, accountant):
    part = make_part('A1', price='100.00')
    first = make_order(company, {part.pk: 2})
    second = make_order(company, {part.pk: 1})

    payments = register_customer_payment(company, '400.00', BANK, accountant, orders=[second, first])

    assert [(payment.order, payment.amount) for payment in payments] == [
        (first, Decimal('180.00')),
        (second, Decimal('90.00')),
        (None, Decimal('130.00')),
    ]
    assert get_advance(company) == Decimal('130.00')
    assert get_customer_finance(company).advance == Decimal('130.00')


def test_transaction_id_only_on_first_document(make_order, person, make_part, accountant):
    order = make_order(person, {make_part('A1', price='100.00').pk: 1})

    payments = register_customer_payment(
        person, '150.00', CASH, accountant, orders=[order], external_transaction_id='TX-9'
    )

    assert [payment.external_transaction_id for payment in payments] == ['TX-9', '']


def test_full_online_payment_marks_order_paid(make_order, person, make_part, accountant):
    order = make_order(person, {make_part('A1', price='100.00').pk: 1}, payment_method='online')

    register_customer_payment(person, '60.00', CASH, accountant, orders=[order])
    order.refresh_from_db()
    assert order.status == Order.Status.NEW

    register_customer_payment(person, '40.00', CASH, accountant, orders=[order])
    order.refresh_from_db()
    assert order.status == Order.Status.PAID
    assert list(order.status_changes.values_list('status', flat=True)) == ['new', 'awaiting_payment', 'paid']


def test_on_delivery_payment_keeps_status(make_order, person, make_part, accountant):
    order = make_order(person, {make_part('A1').pk: 1})

    register_customer_payment(person, order.total, CASH, accountant, orders=[order])

    order.refresh_from_db()
    assert order.status == Order.Status.NEW


def test_payment_validation(make_order, person, company, make_part, accountant, manager):
    foreign = make_order(company, {make_part('A1').pk: 1})
    cancelled = make_order(person, {make_part('B2').pk: 1})
    change_order_status(cancelled, Order.Status.CANCELLED, manager, 'No')

    with pytest.raises(PaymentError):
        register_customer_payment(person, '0', CASH, accountant)
    with pytest.raises(PaymentError, match='another customer'):
        register_customer_payment(person, '10', CASH, accountant, orders=[foreign])
    with pytest.raises(PaymentError, match='cancelled'):
        register_customer_payment(person, '10', CASH, accountant, orders=[cancelled])
    assert not CustomerPayment.objects.exists()


def test_receivable_matches_manual_calculation(make_order, company, make_part, accountant, manager):
    part = make_part('A1', price='100.00')
    shipped_one = ship(make_order(company, {part.pk: 3}, payment_method='deferred'), manager)
    shipped_two = ship(make_order(company, {part.pk: 2}, payment_method='deferred'), manager)
    make_order(company, {part.pk: 1}, payment_method='deferred')
    register_customer_payment(company, '200.00', BANK, accountant, orders=[shipped_one])

    expected = shipped_one.total + shipped_two.total - Decimal('200.00')
    assert expected == Decimal('250.00')
    assert get_receivable(company) == expected


def test_overdue_customer_cannot_receive_deferred_shipment(make_order, company, make_part, manager, accountant):
    part = make_part('A1', price='100.00')
    ship(make_order(company, {part.pk: 1}, payment_method='deferred'), manager, days_ago=10)
    order = make_order(company, {part.pk: 1}, payment_method='deferred')
    for status in (Order.Status.CONFIRMED, Order.Status.ASSEMBLED):
        change_order_status(order, status, manager)

    with pytest.raises(StatusChangeError, match='overdue'):
        change_order_status(order, Order.Status.SHIPPED, manager)

    register_customer_payment(company, '90.00', BANK, accountant)
    shipped_debt = Order.objects.filter(customer=company, status=Order.Status.SHIPPED).get()
    register_customer_payment(company, shipped_debt.total, BANK, accountant, orders=[shipped_debt])
    change_order_status(order, Order.Status.SHIPPED, manager)


def test_over_limit_customer_cannot_receive_deferred_shipment(make_order, company, make_part, manager):
    order = make_order(company, {make_part('A1', price='100.00').pk: 5}, payment_method='deferred')
    for status in (Order.Status.CONFIRMED, Order.Status.ASSEMBLED):
        change_order_status(order, status, manager)
    Customer.objects.filter(pk=company.pk).update(credit_limit=Decimal('100.00'))

    with pytest.raises(StatusChangeError, match='credit limit'):
        change_order_status(order, Order.Status.SHIPPED, manager)


def test_refund_payout(make_order, person, make_part, accountant, manager):
    order = make_order(person, {make_part('A1').pk: 1})
    register_customer_payment(person, order.total, CASH, accountant, orders=[order])
    change_order_status(order, Order.Status.CANCELLED, manager, 'Gone')
    refund = CustomerRefund.objects.get()

    pay_refund(refund, accountant)

    refund.refresh_from_db()
    assert (refund.status, refund.paid_on) == (CustomerRefund.Status.PAID, timezone.localdate())
    with pytest.raises(PaymentError):
        pay_refund(refund, accountant)


@pytest.fixture
def purchase(make_part, accountant):
    supplier = Supplier.objects.create(name='Supplier', edrpou='87654321')
    purchase = Purchase.objects.create(supplier=supplier, created_by=accountant, status=Purchase.Status.PLACED)
    PurchaseItem.objects.create(
        purchase=purchase, part=make_part('A1', quantity=0), quantity_ordered=10, purchase_price=Decimal('20.00')
    )
    return purchase


def test_supplier_payable_matches_manual_calculation(purchase, accountant):
    keeper = make_staff(roles.WAREHOUSE_KEEPER)
    item = purchase.items.get()
    register_supplier_payment(purchase, '50.00', BANK, accountant)
    receive_purchase(purchase, {item.pk: 6}, keeper)
    supplier_return = SupplierReturn.objects.create(
        purchase_item=item, quantity=1, reason=ReturnReason.objects.get(code='defect'), amount=Decimal('20.00')
    )
    ship_supplier_return(supplier_return, keeper)

    balance = get_purchase_balance(purchase)
    assert (balance.ordered, balance.received, balance.paid, balance.returned) == (
        Decimal('200.00'),
        Decimal('120.00'),
        Decimal('50.00'),
        Decimal('20.00'),
    )
    assert balance.payable == Decimal('50.00')
    assert get_payable(purchase.supplier) == Decimal('50.00')


def test_supplier_payment_limit_and_partial(purchase, accountant):
    register_supplier_payment(purchase, '120.00', BANK, accountant)
    register_supplier_payment(purchase, '80.00', BANK, accountant)

    with pytest.raises(PaymentError, match='exceeds'):
        register_supplier_payment(purchase, '0.01', BANK, accountant)
    assert SupplierPayment.objects.filter(purchase=purchase).count() == 2


def test_draft_purchase_cannot_be_paid(purchase, accountant):
    Purchase.objects.filter(pk=purchase.pk).update(status=Purchase.Status.DRAFT)

    with pytest.raises(PaymentError):
        register_supplier_payment(purchase, '10.00', BANK, accountant)


def test_admin_register_payment_action(client, make_order, person, make_part, accountant):
    first = make_order(person, {make_part('A1', price='100.00').pk: 1})
    second = make_order(person, {make_part('B2', price='50.00').pk: 1})
    client.force_login(accountant)
    url = reverse('admin:orders_order_changelist')

    page = client.post(url, {'action': 'register_payment', '_selected_action': [first.pk, second.pk]})
    assert page.context['due'] == Decimal('150.00')

    client.post(
        url,
        {
            'action': 'register_payment',
            '_selected_action': [first.pk, second.pk],
            'apply': '1',
            'amount': '150.00',
            'method': 'cash',
            'paid_on': '2026-11-09',
            'external_transaction_id': '',
        },
    )

    assert set(CustomerPayment.objects.values_list('order_id', 'amount')) == {
        (first.pk, Decimal('100.00')),
        (second.pk, Decimal('50.00')),
    }


def test_admin_add_payment_records_advance(client, make_order, person, make_part, accountant):
    order = make_order(person, {make_part('A1', price='100.00').pk: 1})
    client.force_login(accountant)

    response = client.post(
        reverse('admin:finance_customerpayment_add'),
        {
            'customer': person.pk,
            'order': order.pk,
            'paid_on': '2026-11-09',
            'amount': '130.00',
            'method': 'cash',
            'external_transaction_id': '',
        },
    )

    assert response.status_code == 302
    assert get_advance(person) == Decimal('30.00')


def test_admin_supplier_payment_over_limit_is_rejected(client, purchase, accountant):
    client.force_login(accountant)

    response = client.post(
        reverse('admin:finance_supplierpayment_add'),
        {'purchase': purchase.pk, 'paid_on': '2026-11-09', 'amount': '500.00', 'method': 'bank_transfer'},
    )

    assert response.status_code == 200
    assert not SupplierPayment.objects.exists()


def test_admin_refund_payout_action(client, make_order, person, make_part, accountant, manager):
    order = make_order(person, {make_part('A1').pk: 1})
    register_customer_payment(person, order.total, CASH, accountant, orders=[order])
    change_order_status(order, Order.Status.CANCELLED, manager, 'Gone')
    client.force_login(accountant)

    client.post(
        reverse('admin:finance_customerrefund_changelist'),
        {'action': 'mark_paid_out', '_selected_action': [CustomerRefund.objects.get().pk]},
    )

    assert CustomerRefund.objects.get().status == CustomerRefund.Status.PAID
