import importlib
from datetime import timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone

from accounts.services import sync_roles, sync_staff_flag
from orders.models import Order
from orders.services import change_order_status
from references.models import DeliveryMethod, PaymentMethod, ReturnReason

PASSWORD = 'Str0ng-pass-phrase'
CHECKOUT_DATA = {
    'payment_method': 'on_delivery',
    'delivery_method': 'pickup',
    'contact_phone': '+380501234567',
}


def make_staff(role, email=None):
    sync_roles()
    user = get_user_model().objects.create_user(email or f'{role.replace(" ", "").lower()}@example.com', PASSWORD)
    user.groups.add(Group.objects.get(name=role))
    sync_staff_flag(user)
    return user


def seed_references():
    importlib.import_module('references.migrations.0001_initial_20261108182700').seed(apps, None)


def with_references(data):
    data = dict(data)
    for name, model in (('payment_method', PaymentMethod), ('delivery_method', DeliveryMethod)):
        if isinstance(data.get(name), str):
            data[name] = model.objects.get(code=data[name])
    return data


def return_lines(lines):
    return {
        item_id: (quantity, ReturnReason.objects.filter(code=reason).first() if reason else None)
        for item_id, (quantity, reason) in lines.items()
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
