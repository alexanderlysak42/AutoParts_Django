from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.db.models import DecimalField, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.choices import PaymentKind
from orders.models import CustomerReturn, Order

from .models import CustomerPayment, CustomerRefund, SupplierPayment

ZERO = Decimal('0.00')
MONEY = DecimalField(max_digits=12, decimal_places=2)


def get_credit_exposure(customer):
    orders = Order.objects.filter(customer=customer, payment_method__kind=PaymentKind.DEFERRED).exclude(
        status=Order.Status.CANCELLED
    )
    ordered = orders.aggregate(total=Sum('total'))['total'] or Decimal('0')
    paid = CustomerPayment.objects.filter(order__in=orders).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    return max(ordered - paid, Decimal('0'))


def get_free_credit(customer):
    return max(customer.credit_limit - get_credit_exposure(customer), Decimal('0'))


def refunded_returns():
    return CustomerReturn.objects.filter(status=CustomerReturn.Status.REFUNDED)


def get_refunds_paid(customer=None, order=None):
    refunds = CustomerRefund.objects.filter(status=CustomerRefund.Status.PAID)
    if customer is not None:
        refunds = refunds.filter(customer=customer)
    if order is not None:
        refunds = refunds.filter(order=order)
    return refunds.aggregate(total=Sum('amount'))['total'] or ZERO


def get_receivable(customer):
    shipped = Order.objects.filter(customer=customer, status__in=Order.SHIPPED_STATUSES)
    shipped_total = shipped.aggregate(total=Sum('total'))['total'] or ZERO
    paid = CustomerPayment.objects.filter(customer=customer).aggregate(total=Sum('amount'))['total'] or ZERO
    paid -= get_refunds_paid(customer=customer)
    refunded = (
        refunded_returns().filter(order_item__order__customer=customer).aggregate(total=Sum('refund_amount'))['total']
        or ZERO
    )
    return max(shipped_total - paid - refunded, ZERO)


def annotate_balance(orders):
    paid = (
        CustomerPayment.objects.filter(order=OuterRef('pk'))
        .values('order')
        .annotate(total=Sum('amount'))
        .values('total')
    )
    refunded = (
        refunded_returns()
        .filter(order_item__order=OuterRef('pk'))
        .values('order_item__order')
        .annotate(total=Sum('refund_amount'))
        .values('total')
    )
    return orders.annotate(
        paid=Coalesce(Subquery(paid, output_field=MONEY), Value(ZERO), output_field=MONEY),
        refunded=Coalesce(Subquery(refunded, output_field=MONEY), Value(ZERO), output_field=MONEY),
    )


def get_order_balance(order):
    order = annotate_balance(Order.objects.filter(pk=order.pk)).get()
    return max(order.total - order.paid - order.refunded, ZERO)


def due_date(order, payment_delay_days):
    if order.shipped_at is None:
        return None
    return timezone.localdate(order.shipped_at) + timedelta(days=payment_delay_days)


def get_overdue_orders(customer, today=None):
    today = today or timezone.localdate()
    orders = annotate_balance(
        Order.objects.filter(
            customer=customer, payment_method__kind=PaymentKind.DEFERRED, status__in=Order.SHIPPED_STATUSES
        )
    ).order_by('shipped_at', 'id')
    overdue = []
    for order in orders:
        order.balance = max(order.total - order.paid - order.refunded, ZERO)
        order.due_date = due_date(order, customer.payment_delay_days)
        if order.balance > 0 and order.due_date < today:
            order.days_overdue = (today - order.due_date).days
            overdue.append(order)
    return overdue


def get_advance(customer):
    return (
        CustomerPayment.objects.filter(customer=customer, order__isnull=True).aggregate(total=Sum('amount'))['total']
        or ZERO
    )


def sum_amount(queryset, expression='amount'):
    return queryset.aggregate(total=Sum(expression, output_field=MONEY))['total'] or ZERO


@dataclass
class PurchaseBalance:
    ordered: Decimal
    received: Decimal
    paid: Decimal
    returned: Decimal

    @property
    def payable(self):
        return max(self.received - self.paid - self.returned, ZERO)

    @property
    def payable_limit(self):
        return max(self.ordered - self.paid - self.returned, ZERO)


def supplier_returns_done():
    from purchasing.models import SupplierReturn

    return SupplierReturn.objects.filter(status__in=[SupplierReturn.Status.SHIPPED, SupplierReturn.Status.REFUNDED])


def get_purchase_balance(purchase):
    items = purchase.items.all()
    return PurchaseBalance(
        ordered=sum_amount(items, F('quantity_ordered') * F('purchase_price')),
        received=sum_amount(items, F('quantity_received') * F('purchase_price')),
        paid=sum_amount(SupplierPayment.objects.filter(purchase=purchase)),
        returned=sum_amount(supplier_returns_done().filter(purchase_item__purchase=purchase)),
    )


def get_payable(supplier):
    from purchasing.models import Purchase, PurchaseItem

    items = PurchaseItem.objects.filter(purchase__supplier=supplier).exclude(purchase__status=Purchase.Status.CANCELLED)
    received = sum_amount(items, F('quantity_received') * F('purchase_price'))
    paid = sum_amount(SupplierPayment.objects.filter(supplier=supplier))
    returned = sum_amount(supplier_returns_done().filter(purchase_item__purchase__supplier=supplier))
    return received - paid - returned


@dataclass
class CustomerFinance:
    credit_limit: Decimal
    used: Decimal
    free: Decimal
    receivable: Decimal
    payment_delay_days: int
    overdue_orders: list = field(default_factory=list)
    advance: Decimal = ZERO

    @property
    def overdue_total(self):
        return sum((order.balance for order in self.overdue_orders), ZERO)


def get_customer_finance(customer, today=None):
    used = get_credit_exposure(customer)
    return CustomerFinance(
        credit_limit=customer.credit_limit,
        used=used,
        free=max(customer.credit_limit - used, ZERO),
        receivable=get_receivable(customer),
        payment_delay_days=customer.payment_delay_days,
        overdue_orders=get_overdue_orders(customer, today),
        advance=get_advance(customer),
    )
