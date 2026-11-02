CLIENT = 'Client'
SALES_MANAGER = 'Sales Manager'
PURCHASING_MANAGER = 'Purchasing Manager'
ACCOUNTANT = 'Accountant'
WAREHOUSE_KEEPER = 'Warehouse keeper'
ADMINISTRATOR = 'Administrator'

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
