from datetime import timedelta

from django.utils import timezone

from orders.models import Order
from orders.services import change_order_status

PASSWORD = 'Str0ng-pass-phrase'
CHECKOUT_DATA = {
    'payment_method': 'on_delivery',
    'delivery_method': 'pickup',
    'contact_phone': '+380501234567',
}


def ship(order, user, days_ago=0, complete=False):
    for status in (Order.Status.CONFIRMED, Order.Status.ASSEMBLED, Order.Status.SHIPPED):
        change_order_status(order, status, user)
    if complete:
        change_order_status(order, Order.Status.COMPLETED, user)
    shipped_at = timezone.now() - timedelta(days=days_ago)
    Order.objects.filter(pk=order.pk).update(shipped_at=shipped_at)
    order.refresh_from_db()
    return order
