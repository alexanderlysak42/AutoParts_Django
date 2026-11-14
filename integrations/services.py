import logging
import secrets

from django.contrib.admin.models import CHANGE, LogEntry
from django.db import transaction
from django.utils.translation import gettext as _

from core.choices import DeliveryKind, PaymentKind
from finance.models import CustomerPayment
from finance.payments import PaymentError, register_customer_payment
from finance.services import ZERO, get_order_balance
from orders.models import Order
from orders.services import change_order_status

from . import delivery
from .models import PaymentTransaction
from .payments import SUCCESS, PaymentProviderError, get_payment_provider

logger = logging.getLogger(__name__)

PAYABLE_STATUSES = (Order.Status.NEW, Order.Status.AWAITING_PAYMENT)


class WaybillError(Exception):
    pass


def can_pay_online(order):
    return (
        order.payment_method.kind == PaymentKind.ONLINE
        and order.status in PAYABLE_STATUSES
        and get_order_balance(order) > 0
    )


def start_payment(order, customer):
    provider = get_payment_provider()
    with transaction.atomic():
        order = (
            Order.objects.select_for_update(of=('self',))
            .select_related('payment_method')
            .filter(pk=order.pk, customer=customer)
            .first()
        )
        if order is None or not can_pay_online(order):
            raise PaymentProviderError(_('This order cannot be paid online.'))
        if order.status == Order.Status.NEW:
            change_order_status(order, Order.Status.AWAITING_PAYMENT, customer.user)
        return PaymentTransaction.objects.create(
            order=order,
            provider=provider.code,
            reference=f'order-{order.pk}-{secrets.token_hex(4)}',
            amount=get_order_balance(order),
        )


def register_transaction_payment(payment_tx, result):
    order = payment_tx.order
    customer = order.customer
    if result.amount <= 0:
        raise PaymentProviderError(_('The payment service returned an unexpected response.'))
    external_id = result.external_id or payment_tx.reference
    try:
        payments = register_customer_payment(
            customer,
            result.amount,
            CustomerPayment.Method.CARD,
            customer.user,
            orders=[order],
            external_transaction_id=external_id,
        )
    except PaymentError as error:
        logger.warning('Payment %s for order %s saved as advance: %s', payment_tx.reference, order.pk, error)
        payments = register_customer_payment(
            customer,
            result.amount,
            CustomerPayment.Method.CARD,
            customer.user,
            external_transaction_id=external_id,
        )
        payment_tx.error = str(error)
    payment_tx.payment = payments[0]


def apply_payment_result(result):
    with transaction.atomic():
        payment_tx = (
            PaymentTransaction.objects.select_for_update(of=('self',))
            .select_related('order__customer__user')
            .filter(reference=result.reference)
            .first()
        )
        if payment_tx is None:
            raise PaymentProviderError(_('Unknown payment %(reference)s.') % {'reference': result.reference})
        if payment_tx.status == PaymentTransaction.Status.SUCCESS:
            return payment_tx
        payment_tx.payload = result.raw
        payment_tx.external_id = result.external_id or payment_tx.external_id
        if result.status == SUCCESS:
            register_transaction_payment(payment_tx, result)
        payment_tx.status = result.status
        payment_tx.save()
    return payment_tx


def sync_payment(payment_tx):
    if payment_tx.status in PaymentTransaction.FINAL_STATUSES:
        return payment_tx
    result = get_payment_provider().fetch_status(payment_tx)
    if result is None:
        return payment_tx
    return apply_payment_result(result)


def check_waybill(order):
    number = order.number
    if order.delivery_method.kind != DeliveryKind.COURIER:
        raise WaybillError(
            _('Order %(number)s is picked up by the customer and needs no waybill.') % {'number': number}
        )
    if order.status != Order.Status.ASSEMBLED:
        raise WaybillError(_('Order %(number)s must be assembled before a waybill is created.') % {'number': number})
    if order.waybill_number:
        raise WaybillError(_('Order %(number)s already has a waybill.') % {'number': number})
    if not order.delivery_city_ref or not order.delivery_warehouse_ref:
        raise WaybillError(_('Order %(number)s has no delivery city or branch.') % {'number': number})


def cash_on_delivery(order):
    if order.payment_method.kind != PaymentKind.ON_DELIVERY:
        return ZERO
    return get_order_balance(order)


def create_waybill(order, user):
    provider = delivery.get_provider()
    if not getattr(provider, 'creates_waybills', False):
        raise WaybillError(_('The delivery service does not create waybills. Enter the waybill number manually.'))
    order = (
        Order.objects.select_related('customer__user', 'delivery_method', 'payment_method')
        .prefetch_related('items__part')
        .get(pk=order.pk)
    )
    check_waybill(order)
    try:
        waybill = provider.create_waybill(order, cash_on_delivery(order))
    except delivery.DeliveryError as error:
        raise WaybillError(_('Order %(number)s: %(error)s') % {'number': order.number, 'error': error}) from error
    with transaction.atomic():
        locked = Order.objects.select_for_update().get(pk=order.pk)
        if locked.waybill_number:
            raise WaybillError(_('Order %(number)s already has a waybill.') % {'number': order.number})
        locked.waybill_number = waybill.number
        locked.waybill_ref = waybill.ref
        locked.save(update_fields=['waybill_number', 'waybill_ref', 'updated_at'])
        LogEntry.objects.log_actions(
            user_id=user.pk,
            queryset=[locked],
            action_flag=CHANGE,
            change_message=[{'changed': {'fields': ['waybill_number']}}],
            single_object=True,
        )
    return locked
