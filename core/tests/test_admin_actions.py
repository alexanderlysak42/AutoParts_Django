from decimal import Decimal

import pytest
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from catalog.models import Part
from customers.models import Customer
from orders.models import Order, OrderItem
from pricing.models import PriceGroup
from purchasing.models import Purchase, PurchaseItem, Supplier

pytestmark = pytest.mark.django_db


@pytest.fixture
def parts():
    return [
        Part.objects.create(sku=f'P-{number}', name=f'Part {number}', manufacturer='Bosch', retail_price='100.50')
        for number in range(3)
    ]


@pytest.fixture
def customer():
    group = PriceGroup.objects.create(name='Wholesale', discount_percent=Decimal('10'))
    user = User.objects.create_user('client@example.com', 'Pass-12345', last_name='Shevchenko')
    return Customer.objects.create(
        user=user,
        type=Customer.Type.COMPANY,
        company_name='Company',
        edrpou='12345678',
        contact_person='Ivan',
        price_group=group,
    )


@pytest.fixture
def supplier():
    return Supplier.objects.create(name='Supplier', edrpou='12345678')


def run_action(client, url, action, objects, follow=False):
    return client.post(
        reverse(url), {'action': action, ACTION_CHECKBOX_NAME: [obj.pk for obj in objects]}, follow=follow
    )


def inline_management(prefix, total=0, initial=0):
    return {
        f'{prefix}-TOTAL_FORMS': str(total),
        f'{prefix}-INITIAL_FORMS': str(initial),
        f'{prefix}-MIN_NUM_FORMS': '0',
        f'{prefix}-MAX_NUM_FORMS': '1000',
    }


def test_export_csv(admin_client, parts):
    response = run_action(admin_client, 'admin:catalog_part_changelist', 'export_csv', parts[:2])

    content = b''.join(response.streaming_content).decode('utf-8')
    lines = content.splitlines()
    assert response['Content-Type'] == 'text/csv; charset=utf-8'
    assert response['Content-Disposition'].startswith('attachment; filename="part_')
    assert content.startswith('﻿')
    assert lines[0].lstrip('﻿').split(';')[:3] == ['SKU', 'Name', 'Manufacturer']
    assert len(lines) == 3
    assert 'P-0;Part 0;Bosch;100.50;;Yes' in content


def test_make_inactive(admin_client, parts):
    run_action(admin_client, 'admin:catalog_part_changelist', 'make_inactive', parts[:2])

    assert list(Part.objects.order_by('sku').values_list('is_active', flat=True)) == [False, False, True]


def test_cancel_action_asks_reason_and_skips_not_allowed(admin_client, customer):
    new = Order.objects.create(customer=customer, payment_method_id='online', delivery_method_id='pickup')
    completed = Order.objects.create(
        customer=customer,
        payment_method_id='online',
        delivery_method_id='pickup',
        status=Order.Status.COMPLETED,
        shipped_at=timezone.now(),
    )
    url = 'admin:orders_order_changelist'

    form_page = run_action(admin_client, url, 'mark_cancelled', [new, completed])
    response = admin_client.post(
        reverse(url),
        {
            'action': 'mark_cancelled',
            ACTION_CHECKBOX_NAME: [new.pk, completed.pk],
            'apply': '1',
            'reason': 'Customer changed their mind',
        },
    )

    assert form_page.status_code == 200
    assert 'reason' in form_page.context['form'].fields
    new.refresh_from_db()
    completed.refresh_from_db()
    assert (new.status, new.cancel_reason) == (Order.Status.CANCELLED, 'Customer changed their mind')
    assert completed.status == Order.Status.COMPLETED
    messages = [str(message) for message in response.wsgi_request._messages]
    assert any('Orders skipped: 1' in message for message in messages)


def test_order_cannot_be_added_in_admin(admin_client, customer, parts):
    order = Order.objects.create(customer=customer, payment_method_id='online', delivery_method_id='pickup')
    OrderItem.objects.create(order=order, part=parts[0], quantity=1, sale_price='10')

    assert admin_client.get(reverse('admin:orders_order_add')).status_code == 403
    response = admin_client.get(reverse('admin:orders_order_change', args=[order.pk]))
    formset = next(f for f in response.context['inline_admin_formsets'] if f.formset.prefix == 'items')
    assert not formset.has_add_permission
    assert not formset.has_change_permission


def test_purchase_sets_author_and_total(admin_client, admin_user, supplier, parts):
    data = {
        'supplier': supplier.pk,
        'purchase_date': '2026-11-03',
        **inline_management('items', total=2),
        'items-0-part': parts[0].pk,
        'items-0-quantity_ordered': '3',
        'items-0-purchase_price': '40.00',
        'items-1-part': parts[1].pk,
        'items-1-quantity_ordered': '1',
        'items-1-purchase_price': '15.50',
        **inline_management('payments'),
    }

    response = admin_client.post(reverse('admin:purchasing_purchase_add'), data)

    assert response.status_code == 302
    purchase = Purchase.objects.get()
    assert purchase.created_by == admin_user
    assert purchase.total == Decimal('135.50')
    assert PurchaseItem.objects.filter(quantity_received=0).count() == 2


def test_placed_purchase_items_are_read_only(admin_client, admin_user, supplier, parts):
    purchase = Purchase.objects.create(supplier=supplier, created_by=admin_user, status=Purchase.Status.PLACED)
    PurchaseItem.objects.create(purchase=purchase, part=parts[0], quantity_ordered=1, purchase_price='10')

    response = admin_client.get(reverse('admin:purchasing_purchase_change', args=[purchase.pk]))

    formset = next(f for f in response.context['inline_admin_formsets'] if f.formset.prefix == 'items')
    assert not formset.has_add_permission
    assert 'quantity_ordered' not in formset.formset.forms[0].fields


def test_document_search_by_number(admin_client, customer):
    orders = [
        Order.objects.create(customer=customer, payment_method_id='online', delivery_method_id='pickup')
        for _ in range(3)
    ]
    target = orders[1]

    response = admin_client.get(reverse('admin:orders_order_changelist'), {'q': target.number})

    assert list(response.context['cl'].result_list) == [target]
