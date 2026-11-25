from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

HELP_ROLES = (
    {
        'title': _('Client (retail and company)'),
        'who': _('Browses the catalog, places and pays for orders, tracks them and requests returns.'),
        'tasks': (
            _('Search parts by SKU or name; the price shown is your price.'),
            _('Add parts to the cart and check out with a delivery and payment method.'),
            _('Follow order status and the waybill number in "My orders".'),
            _('Request a return within 14 days of shipment.'),
            _('Companies: see the credit limit, debt and overdue payments in the cabinet.'),
        ),
    },
    {
        'title': _('Sales manager'),
        'who': _('Processes new orders, manages customers and reviews returns.'),
        'tasks': (
            _('Open the "Requires processing" queue and confirm or cancel orders.'),
            _('Cancelling requires a reason; a paid order creates a refund for the accountant.'),
            _('A company order with deferred payment is blocked if the credit limit is exceeded.'),
            _('Approve or reject return requests with a comment.'),
            _('Build the sales report by part or by customer (revenue and quantity).'),
        ),
    },
    {
        'title': _('Purchasing manager'),
        'who': _('Keeps suppliers and their offers, creates purchases and returns to suppliers.'),
        'tasks': (
            _('Compare supplier prices for a part; the best offer is highlighted.'),
            _('Create a purchase; the price is taken from the supplier offer.'),
            _('Form a purchase from the parts below minimum stock.'),
            _('Build the report on purchases and payables by supplier.'),
        ),
    },
    {
        'title': _('Accountant'),
        'who': _('Registers customer payments and supplier payments, controls debts and prepares financial reports.'),
        'tasks': (
            _('Register a customer payment; the amount above the order total becomes an advance.'),
            _('Register a supplier payment against a purchase, partial payments are allowed.'),
            _('Set credit limits and deferral days for companies.'),
            _('Mark refunds as paid after the money is returned to the customer.'),
            _('Build profit and margin reports, receivables and payables, export to XLSX, PDF or CSV.'),
        ),
    },
    {
        'title': _('Warehouse keeper'),
        'who': _('Receives supplies, ships orders and returns, and watches stock levels.'),
        'tasks': (
            _('Receive a purchase; enter the actual quantity, partial receipt is allowed.'),
            _('Ship a collected order; the stock and reserve are reduced and cost is fixed.'),
            _('Receive an approved customer return; defective items are not put back to stock.'),
            _('Watch the stock list and the low-stock notifications.'),
        ),
    },
    {
        'title': _('Administrator'),
        'who': _('Manages the catalog, prices, price groups, references, users and roles.'),
        'tasks': (
            _('Add parts or import a price list (CSV or XLSX) with a check before saving.'),
            _('Set retail prices, price groups and fixed wholesale prices.'),
            _('Create staff accounts, assign roles and block users.'),
            _('Configure payment methods, delivery methods, return reasons and order statuses.'),
        ),
    },
)


def index(request):
    return render(request, 'core/index.html')


def help_page(request):
    return render(request, 'core/help.html', {'roles': HELP_ROLES})
