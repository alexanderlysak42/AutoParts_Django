CLIENT = 'Client'
SALES_MANAGER = 'Sales Manager'
PURCHASING_MANAGER = 'Purchasing Manager'
ACCOUNTANT = 'Accountant'
WAREHOUSE_KEEPER = 'Warehouse keeper'
ADMINISTRATOR = 'Administrator'

STAFF_ROLES = (SALES_MANAGER, PURCHASING_MANAGER, ACCOUNTANT, WAREHOUSE_KEEPER, ADMINISTRATOR)

CRUD = ['view', 'add', 'change', 'delete']

ROLE_PERMISSIONS = {
    CLIENT: {},
    SALES_MANAGER: {
        'catalog.part': ['view'],
        'pricing.pricegroup': ['view'],
        'pricing.wholesaleprice': ['view'],
        'customers.customer': ['view', 'change'],
        'orders.order': ['view', 'add', 'change'],
        'orders.orderitem': CRUD,
        'orders.customerreturn': ['view', 'add', 'change'],
        'warehouse.stock': ['view'],
        'finance.customerpayment': ['view'],
    },
    PURCHASING_MANAGER: {
        'catalog.part': ['view', 'add', 'change'],
        'purchasing.supplier': ['view', 'add', 'change'],
        'purchasing.supplieroffer': CRUD,
        'purchasing.purchase': ['view', 'add', 'change'],
        'purchasing.purchaseitem': CRUD,
        'purchasing.supplierreturn': ['view', 'add', 'change'],
        'warehouse.stock': ['view'],
    },
    ACCOUNTANT: {
        'customers.customer': ['view'],
        'orders.order': ['view'],
        'orders.customerreturn': ['view', 'change'],
        'purchasing.purchase': ['view'],
        'purchasing.supplierreturn': ['view', 'change'],
        'finance.customerpayment': ['view', 'add', 'change'],
        'finance.supplierpayment': ['view', 'add', 'change'],
    },
    WAREHOUSE_KEEPER: {
        'catalog.part': ['view'],
        'orders.order': ['view'],
        'orders.orderitem': ['view'],
        'orders.customerreturn': ['view', 'change'],
        'purchasing.purchase': ['view'],
        'purchasing.purchaseitem': ['view', 'change'],
        'purchasing.supplierreturn': ['view', 'change'],
        'warehouse.stock': ['view', 'change'],
        'warehouse.stockmovement': ['view'],
    },
    ADMINISTRATOR: {
        'accounts.user': CRUD,
        'customers.customer': CRUD,
        'catalog.part': CRUD,
        'pricing.pricegroup': CRUD,
        'pricing.wholesaleprice': CRUD,
        'purchasing.supplier': CRUD,
        'purchasing.supplieroffer': CRUD,
        'purchasing.purchase': ['view'],
        'orders.order': ['view'],
        'warehouse.stock': ['view'],
        'warehouse.stockmovement': ['view'],
    },
}
