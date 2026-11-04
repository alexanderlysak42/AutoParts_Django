from datetime import timedelta

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

pytestmark = pytest.mark.django_db(transaction=True)

BEFORE = ('orders', '0002_cart_and_order_contacts_20261103050636')
AFTER = ('orders', '0003_cabinet_20261104090833')


def migrate(target):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate([target])
    return executor.loader.project_state([target]).apps


def test_history_and_shipped_at_are_filled():
    apps = migrate(BEFORE)
    try:
        User = apps.get_model('accounts', 'User')
        Customer = apps.get_model('customers', 'Customer')
        Order = apps.get_model('orders', 'Order')
        user = User.objects.create(email='old@example.com')
        customer = Customer.objects.create(user=user, type='person')
        ordered_at = timezone.now() - timedelta(days=5)
        shipped = Order.objects.create(
            customer=customer,
            status='shipped',
            payment_method='online',
            delivery_method='pickup',
            ordered_at=ordered_at,
        )
        new = Order.objects.create(customer=customer, status='new', payment_method='online', delivery_method='pickup')

        apps = migrate(AFTER)

        Order = apps.get_model('orders', 'Order')
        OrderStatusChange = apps.get_model('orders', 'OrderStatusChange')
        assert Order.objects.get(pk=shipped.pk).shipped_at is not None
        assert Order.objects.get(pk=new.pk).shipped_at is None
        assert set(OrderStatusChange.objects.values_list('order_id', 'status', 'changed_at')) == {
            (shipped.pk, 'shipped', ordered_at),
            (new.pk, 'new', Order.objects.get(pk=new.pk).ordered_at),
        }
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
