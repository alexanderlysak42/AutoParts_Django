import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from accounts import roles
from accounts.models import User
from accounts.services import sync_roles, sync_staff_flag
from customers.models import Customer

pytestmark = pytest.mark.django_db

VISIBLE_MODELS = {
    roles.SALES_MANAGER: {
        'part',
        'pricegroup',
        'wholesaleprice',
        'customer',
        'order',
        'customerreturn',
        'stock',
        'stockmovement',
        'customerpayment',
        'customerrefund',
        'paymenttransaction',
        'paymentmethod',
        'deliverymethod',
        'returnreason',
        'orderstatus',
        'financialreport',
    },
    roles.PURCHASING_MANAGER: {
        'part',
        'supplier',
        'supplieroffer',
        'purchase',
        'supplierreturn',
        'stock',
        'stockmovement',
        'supplierpayment',
        'lowstocknotification',
        'financialreport',
    },
    roles.ACCOUNTANT: {
        'customer',
        'order',
        'customerreturn',
        'supplier',
        'purchase',
        'supplierreturn',
        'customerpayment',
        'supplierpayment',
        'customerrefund',
        'paymenttransaction',
        'financialreport',
    },
    roles.WAREHOUSE_KEEPER: {'part', 'order', 'customerreturn', 'purchase', 'supplierreturn', 'stock', 'stockmovement'},
    roles.ADMINISTRATOR: {
        'user',
        'group',
        'customer',
        'part',
        'pricegroup',
        'wholesaleprice',
        'supplier',
        'supplieroffer',
        'purchase',
        'order',
        'stock',
        'stockmovement',
        'paymentmethod',
        'deliverymethod',
        'returnreason',
        'orderstatus',
        'customerrefund',
        'paymenttransaction',
        'lowstocknotification',
        'financialreport',
    },
}


def make_staff(role):
    sync_roles()
    user = User.objects.create_user(f'{role.replace(" ", "").lower()}@example.com', 'Pass-12345')
    user.groups.add(Group.objects.get(name=role))
    sync_staff_flag(user)
    return user


def action_names(response):
    return {name for name, _label in response.context['action_form'].fields['action'].choices if name}


@pytest.mark.parametrize('role', roles.STAFF_ROLES)
def test_role_sees_only_own_models(client, role):
    client.force_login(make_staff(role))

    response = client.get(reverse('admin:index'))

    visible = {model['object_name'].lower() for app in response.context['available_apps'] for model in app['models']}
    assert visible == VISIBLE_MODELS[role]


@pytest.mark.parametrize(
    ('role', 'url', 'status'),
    [
        (roles.SALES_MANAGER, 'admin:purchasing_supplier_changelist', 403),
        (roles.SALES_MANAGER, 'admin:orders_order_add', 403),
        (roles.SALES_MANAGER, 'admin:orders_order_changelist', 200),
        (roles.PURCHASING_MANAGER, 'admin:orders_order_changelist', 403),
        (roles.PURCHASING_MANAGER, 'admin:purchasing_supplier_add', 200),
        (roles.PURCHASING_MANAGER, 'admin:purchasing_supplieroffer_add', 200),
        (roles.ACCOUNTANT, 'admin:catalog_part_changelist', 403),
        (roles.ACCOUNTANT, 'admin:finance_customerpayment_add', 200),
        (roles.WAREHOUSE_KEEPER, 'admin:finance_customerpayment_changelist', 403),
        (roles.WAREHOUSE_KEEPER, 'admin:warehouse_stockmovement_add', 403),
        (roles.ADMINISTRATOR, 'admin:catalog_part_add', 200),
        (roles.ADMINISTRATOR, 'admin:pricing_wholesaleprice_add', 200),
        (roles.ADMINISTRATOR, 'admin:orders_order_add', 403),
    ],
)
def test_role_page_access(client, role, url, status):
    client.force_login(make_staff(role))

    assert client.get(reverse(url)).status_code == status


@pytest.mark.parametrize(
    ('role', 'url', 'expected', 'absent'),
    [
        (
            roles.SALES_MANAGER,
            'admin:orders_order_changelist',
            {'export_csv', 'export_xlsx', 'export_pdf', 'mark_confirmed'},
            {'delete_selected'},
        ),
        (
            roles.ACCOUNTANT,
            'admin:orders_order_changelist',
            {'export_csv', 'export_xlsx', 'export_pdf'},
            {'mark_confirmed', 'mark_cancelled'},
        ),
        (
            roles.PURCHASING_MANAGER,
            'admin:purchasing_purchase_changelist',
            {'export_csv', 'export_xlsx', 'export_pdf', 'mark_placed'},
            set(),
        ),
        (
            roles.ADMINISTRATOR,
            'admin:catalog_part_changelist',
            {'export_csv', 'export_xlsx', 'export_pdf', 'make_inactive'},
            set(),
        ),
    ],
)
def test_role_actions(client, role, url, expected, absent):
    client.force_login(make_staff(role))

    names = action_names(client.get(reverse(url)))

    assert expected <= names
    assert not names & absent


def test_credit_terms_are_read_only_for_sales_manager(client):
    customer_user = User.objects.create_user('client@example.com', 'Pass-12345')
    customer = Customer.objects.create(user=customer_user, type=Customer.Type.PERSON)
    client.force_login(make_staff(roles.SALES_MANAGER))

    form = client.get(reverse('admin:customers_customer_change', args=[customer.pk])).context['adminform'].form

    assert 'credit_limit' not in form.fields
    assert 'phone' in form.fields


def test_client_cannot_open_admin(client):
    sync_roles()
    user = User.objects.create_user('buyer@example.com', 'Pass-12345')
    user.groups.add(Group.objects.get(name=roles.CLIENT))
    client.force_login(user)

    response = client.get(reverse('admin:index'))

    assert response.status_code == 302
    assert reverse('admin:login') in response.url
