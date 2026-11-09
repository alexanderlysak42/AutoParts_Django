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
        'orders.order': ['view', 'change'],
        'orders.orderitem': ['view'],
        'orders.orderstatuschange': ['view'],
        'orders.customerreturn': ['view', 'add', 'change'],
        'warehouse.stock': ['view'],
        'warehouse.stockmovement': ['view'],
        'finance.customerpayment': ['view'],
        'finance.customerrefund': ['view'],
        'references.paymentmethod': ['view'],
        'references.deliverymethod': ['view'],
        'references.returnreason': ['view'],
        'references.orderstatus': ['view'],
    },
    PURCHASING_MANAGER: {
        'catalog.part': ['view', 'add', 'change'],
        'purchasing.supplier': ['view', 'add', 'change'],
        'purchasing.supplieroffer': CRUD,
        'purchasing.purchase': ['view', 'add', 'change'],
        'purchasing.purchaseitem': CRUD,
        'purchasing.supplierreturn': ['view', 'add', 'change'],
        'warehouse.stock': ['view'],
        'warehouse.stockmovement': ['view'],
        'warehouse.lowstocknotification': ['view', 'change'],
        'finance.supplierpayment': ['view'],
    },
    ACCOUNTANT: {
        'customers.customer': ['view', 'change', 'manage_credit'],
        'orders.order': ['view'],
        'orders.orderitem': ['view'],
        'orders.orderstatuschange': ['view'],
        'orders.customerreturn': ['view', 'change'],
        'purchasing.supplier': ['view'],
        'purchasing.purchase': ['view'],
        'purchasing.purchaseitem': ['view'],
        'purchasing.supplierreturn': ['view', 'change'],
        'finance.customerpayment': ['view', 'add', 'change'],
        'finance.customerrefund': ['view', 'change'],
        'finance.supplierpayment': ['view', 'add', 'change'],
    },
    WAREHOUSE_KEEPER: {
        'catalog.part': ['view'],
        'orders.order': ['view', 'ship'],
        'orders.orderitem': ['view'],
        'orders.orderstatuschange': ['view'],
        'orders.customerreturn': ['view', 'change'],
        'purchasing.purchase': ['view'],
        'purchasing.purchaseitem': ['view', 'change'],
        'purchasing.supplierreturn': ['view', 'change'],
        'warehouse.stock': ['view', 'change'],
        'warehouse.stockmovement': ['view'],
    },
    ADMINISTRATOR: {
        'accounts.user': CRUD,
        'auth.group': ['view'],
        'customers.customer': CRUD + ['manage_credit'],
        'catalog.part': CRUD,
        'pricing.pricegroup': CRUD,
        'pricing.wholesaleprice': CRUD,
        'purchasing.supplier': CRUD,
        'purchasing.supplieroffer': CRUD,
        'purchasing.purchase': ['view'],
        'purchasing.purchaseitem': ['view'],
        'orders.order': ['view'],
        'orders.orderitem': ['view'],
        'orders.orderstatuschange': ['view'],
        'warehouse.stock': ['view'],
        'warehouse.stockmovement': ['view'],
        'warehouse.lowstocknotification': ['view'],
        'finance.customerrefund': ['view'],
        'references.paymentmethod': CRUD,
        'references.deliverymethod': CRUD,
        'references.returnreason': CRUD,
        'references.orderstatus': ['view', 'change'],
    },
}
