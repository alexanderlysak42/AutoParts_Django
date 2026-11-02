from django.utils.translation import gettext_lazy as _

CLIENT = _('Client')
SALES_MANAGER = _('Sales Manager')
PURCHASING_MANAGER = _('Purchasing Manager')
ACCOUNTANT = _('Accountant')
WAREHOUSE_KEEPER = _('Warehouse keeper')
ADMINISTRATOR = _('Administrator')

STAFF_ROLES = (SALES_MANAGER, PURCHASING_MANAGER, ACCOUNTANT, WAREHOUSE_KEEPER, ADMINISTRATOR)

ROLE_PERMISSIONS = {
    CLIENT: {},
    SALES_MANAGER: {
        'customers.customer': ['view', 'change'],
    },
    PURCHASING_MANAGER: {},
    ACCOUNTANT: {
        'customers.customer': ['view'],
    },
    WAREHOUSE_KEEPER: {},
    ADMINISTRATOR: {
        'accounts.user': ['view', 'add', 'change', 'delete'],
        'customers.customer': ['view', 'add', 'change', 'delete'],
    },
}
