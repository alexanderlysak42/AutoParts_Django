from django.apps import apps
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

SECTIONS = (
    (
        _('Sales'),
        (
            ('orders.order', 'shopping_cart'),
            ('orders.customerreturn', 'assignment_return'),
            ('customers.customer', 'group'),
        ),
    ),
    (
        _('Purchasing'),
        (
            ('purchasing.purchase', 'local_shipping'),
            ('purchasing.supplierreturn', 'undo'),
            ('purchasing.supplier', 'factory'),
            ('purchasing.supplieroffer', 'sell'),
            ('warehouse.lowstocknotification', 'notifications'),
        ),
    ),
    (
        _('Warehouse'),
        (
            ('warehouse.stock', 'inventory_2'),
            ('warehouse.stockmovement', 'swap_vert'),
        ),
    ),
    (
        _('Finance'),
        (
            ('finance.customerpayment', 'payments'),
            ('finance.supplierpayment', 'account_balance'),
            ('finance.customerrefund', 'currency_exchange'),
            ('integrations.paymenttransaction', 'receipt_long'),
            ('reports.financialreport', 'analytics'),
        ),
    ),
    (
        _('Catalog and prices'),
        (
            ('catalog.part', 'build'),
            ('pricing.pricegroup', 'sell'),
            ('pricing.wholesaleprice', 'price_change'),
        ),
    ),
    (
        _('References'),
        (
            ('references.paymentmethod', 'credit_card'),
            ('references.deliverymethod', 'local_shipping'),
            ('references.returnreason', 'report'),
            ('references.orderstatus', 'label'),
        ),
    ),
    (
        _('Users and roles'),
        (
            ('accounts.user', 'person'),
            ('auth.group', 'badge'),
        ),
    ),
)


def get_navigation(request):
    navigation = []
    for title, models in SECTIONS:
        items = []
        for label, icon in models:
            app_label, model_name = label.split('.')
            if not request.user.has_perm(f'{app_label}.view_{model_name}'):
                continue
            model = apps.get_model(app_label, model_name)
            items.append(
                {
                    'title': model._meta.verbose_name_plural,
                    'icon': icon,
                    'link': reverse(f'admin:{app_label}_{model_name}_changelist'),
                }
            )
        if items:
            navigation.append({'title': title, 'separator': True, 'items': items})
    return navigation
