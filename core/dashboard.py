from django.db.models import F
from django.urls import reverse
from django.utils.translation import gettext as _

from orders.models import CustomerReturn, Order
from orders.selectors import AWAITING_PAYMENT, NEEDS_PROCESSING, TO_ASSEMBLE, TO_SHIP, queue_counts
from purchasing.models import Purchase
from warehouse.models import LowStockNotification, Stock


def sales_counters():
    counts = queue_counts()
    orders_url = reverse('admin:orders_order_changelist')
    returns_url = reverse('admin:orders_customerreturn_changelist')
    return [
        (_('Needs processing'), counts[NEEDS_PROCESSING], f'{orders_url}?queue={NEEDS_PROCESSING}'),
        (_('Awaiting payment'), counts[AWAITING_PAYMENT], f'{orders_url}?queue={AWAITING_PAYMENT}'),
        (_('Return requests'), counts['returns'], f'{returns_url}?review=requested'),
    ]


def warehouse_counters():
    orders_url = reverse('admin:orders_order_changelist')
    purchases_url = reverse('admin:purchasing_purchase_changelist')
    returns_url = reverse('admin:orders_customerreturn_changelist')
    to_receive = Purchase.objects.filter(status__in=[Purchase.Status.PLACED, Purchase.Status.PARTIALLY_RECEIVED])
    return [
        (
            _('To assemble'),
            Order.objects.filter(status=Order.Status.CONFIRMED).count(),
            f'{orders_url}?queue={TO_ASSEMBLE}',
        ),
        (_('To ship'), Order.objects.filter(status=Order.Status.ASSEMBLED).count(), f'{orders_url}?queue={TO_SHIP}'),
        (_('Purchases to receive'), to_receive.count(), purchases_url),
        (
            _('Returns to receive'),
            CustomerReturn.objects.filter(status=CustomerReturn.Status.APPROVED).count(),
            f'{returns_url}?review=approved',
        ),
    ]


def purchasing_counters():
    return [
        (
            _('Low stock notifications'),
            LowStockNotification.objects.filter(is_read=False).count(),
            reverse('admin:warehouse_lowstocknotification_changelist') + '?is_read__exact=0',
        ),
        (
            _('Parts below minimum'),
            Stock.objects.filter(quantity__lt=F('min_quantity')).count(),
            reverse('admin:warehouse_stock_changelist') + '?below_minimum=yes',
        ),
    ]


def dashboard_callback(request, context):
    user = request.user
    counters = []
    if user.has_perm('orders.change_order'):
        counters += sales_counters()
    if user.has_perm('orders.ship_order'):
        counters += warehouse_counters()
    if user.has_perm('warehouse.change_lowstocknotification'):
        counters += purchasing_counters()
    if counters:
        context['sales_counters'] = counters
    return context
