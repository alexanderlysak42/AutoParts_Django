from decimal import Decimal

from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from core.choices import PaymentKind
from customers.models import Customer
from orders.models import Order
from orders.services import change_order_status

from .models import CustomerPayment, CustomerRefund, SupplierPayment
from .services import ZERO, annotate_balance, get_purchase_balance


class PaymentError(Exception):
    pass


def log(user, objects, flag, fields=None):
    message = [{'changed': {'fields': fields}}] if fields else [{'added': {}}]
    LogEntry.objects.log_actions(
        user_id=user.pk,
        queryset=list(objects),
        action_flag=flag,
        change_message=message,
        single_object=len(objects) == 1,
    )


def mark_paid_orders(orders, user):
    for order in orders:
        order = annotate_balance(Order.objects.select_related('payment_method').filter(pk=order.pk)).get()
        if order.payment_method.kind != PaymentKind.ONLINE or order.total - order.paid - order.refunded > 0:
            continue
        if order.status == Order.Status.NEW:
            change_order_status(order, Order.Status.AWAITING_PAYMENT, user)
            order.status = Order.Status.AWAITING_PAYMENT
        if order.status == Order.Status.AWAITING_PAYMENT:
            change_order_status(order, Order.Status.PAID, user)


def register_customer_payment(customer, amount, method, user, orders=(), paid_on=None, external_transaction_id=''):
    amount = Decimal(amount)
    if amount <= 0:
        raise PaymentError(_('The payment amount must be greater than zero.'))
    paid_on = paid_on or timezone.localdate()
    external_transaction_id = external_transaction_id.strip()
    with transaction.atomic():
        customer = Customer.objects.select_for_update().get(pk=customer.pk)
        order_ids = sorted({order.pk for order in orders})
        locked = list(
            annotate_balance(Order.objects.select_for_update(of=('self',)).filter(pk__in=order_ids)).order_by(
                'ordered_at', 'id'
            )
        )
        if len(locked) != len(order_ids):
            raise PaymentError(_('Some of the selected orders were not found.'))
        errors = []
        for order in locked:
            if order.customer_id != customer.pk:
                errors.append(_('Order %(number)s belongs to another customer.') % {'number': order.number})
            elif order.status == Order.Status.CANCELLED:
                errors.append(_('Order %(number)s is cancelled.') % {'number': order.number})
        if errors:
            raise PaymentError(' '.join(errors))
        remaining = amount
        lines = []
        for order in locked:
            due = max(order.total - order.paid - order.refunded, ZERO)
            portion = min(due, remaining)
            if portion > 0:
                lines.append((order, portion))
                remaining -= portion
        if remaining > 0:
            lines.append((None, remaining))
        payments = []
        for index, (order, portion) in enumerate(lines):
            payments.append(
                CustomerPayment.objects.create(
                    customer=customer,
                    order=order,
                    amount=portion,
                    method=method,
                    paid_on=paid_on,
                    external_transaction_id=external_transaction_id if index == 0 else '',
                )
            )
        log(user, payments, ADDITION)
        mark_paid_orders([order for order, _portion in lines if order is not None], user)
    return payments


def register_supplier_payment(purchase, amount, method, user, paid_on=None):
    from purchasing.models import Purchase

    amount = Decimal(amount)
    if amount <= 0:
        raise PaymentError(_('The payment amount must be greater than zero.'))
    with transaction.atomic():
        purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
        if purchase.status in (Purchase.Status.DRAFT, Purchase.Status.CANCELLED):
            raise PaymentError(_('Only placed purchases can be paid.'))
        limit = get_purchase_balance(purchase).payable_limit
        if amount > limit:
            raise PaymentError(
                _('The payment exceeds the amount due for purchase %(number)s: %(limit)s UAH.')
                % {'number': purchase.number, 'limit': f'{limit:.2f}'}
            )
        payment = SupplierPayment.objects.create(
            supplier_id=purchase.supplier_id,
            purchase=purchase,
            amount=amount,
            method=method,
            paid_on=paid_on or timezone.localdate(),
        )
        log(user, [payment], ADDITION)
    return payment


def pay_refund(refund, user, paid_on=None):
    with transaction.atomic():
        refund = CustomerRefund.objects.select_for_update().get(pk=refund.pk)
        if not refund.can_change_to(CustomerRefund.Status.PAID):
            raise PaymentError(_('Refund %(number)s has already been paid out.') % {'number': refund.number})
        refund.status = CustomerRefund.Status.PAID
        refund.paid_on = paid_on or timezone.localdate()
        refund.save(update_fields=['status', 'paid_on', 'updated_at'])
        log(user, [refund], CHANGE, ['status', 'paid_on'])
    return refund
