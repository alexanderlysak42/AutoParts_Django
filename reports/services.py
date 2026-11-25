from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import Cast
from django.utils.translation import gettext_lazy as _

from accounts.roles import ACCOUNTANT, ADMINISTRATOR, PURCHASING_MANAGER, SALES_MANAGER
from catalog.models import Part
from customers.models import Customer
from finance.services import get_payable, get_receivable
from orders.models import CustomerReturn, Order, OrderItem
from purchasing.models import Purchase, PurchaseItem, Supplier, SupplierReturn

ZERO = Decimal('0.00')
PERCENT = Decimal('0.01')
MONEY = DecimalField(max_digits=14, decimal_places=2)

FINANCE_ROLES = (ACCOUNTANT, ADMINISTRATOR)
SALES_ROLES = (SALES_MANAGER, *FINANCE_ROLES)
PURCHASING_ROLES = (PURCHASING_MANAGER, *FINANCE_ROLES)

SALES_BY_PART = 'sales_part'
SALES_BY_CUSTOMER = 'sales_customer'
SUPPLIERS = 'suppliers'
DEBT_CUSTOMERS = 'debt_customers'
DEBT_SUPPLIERS = 'debt_suppliers'

REPORT_TYPES = {
    SALES_BY_PART: (_('Sales and profit by part'), SALES_ROLES),
    SALES_BY_CUSTOMER: (_('Sales and profit by customer'), SALES_ROLES),
    SUPPLIERS: (_('Purchases by supplier'), PURCHASING_ROLES),
    DEBT_CUSTOMERS: (_('Customer receivables'), FINANCE_ROLES),
    DEBT_SUPPLIERS: (_('Supplier payables'), PURCHASING_ROLES),
}

SALES_GROUPS = {
    SALES_BY_PART: ('part', 'order_item__part'),
    SALES_BY_CUSTOMER: ('order__customer', 'order_item__order__customer'),
}

COUNTED_RETURN_STATUSES = (CustomerReturn.Status.REQUESTED, CustomerReturn.Status.REJECTED)
PURCHASE_OPEN_STATUSES = (Purchase.Status.PLACED, Purchase.Status.PARTIALLY_RECEIVED, Purchase.Status.RECEIVED)


@dataclass
class Report:
    title: str
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    totals: list | None = None


def allowed_report_types(user):
    if user.is_superuser:
        return list(REPORT_TYPES)
    groups = set(user.groups.values_list('name', flat=True))
    return [key for key, (_title, roles) in REPORT_TYPES.items() if groups & set(roles)]


def can_see_costs(user):
    return user.is_superuser or user.groups.filter(name__in=FINANCE_ROLES).exists()


def _money(expression):
    return ExpressionWrapper(expression, output_field=MONEY)


def _quantity(name):
    return Cast(F(name), MONEY)


def _margin(profit, revenue):
    if not revenue:
        return None
    return (profit / revenue * 100).quantize(PERCENT, rounding=ROUND_HALF_UP)


def _sales_by(report_type, start, end):
    sale_key, return_key = SALES_GROUPS[report_type]
    sale_items = OrderItem.objects.filter(
        order__status__in=Order.SHIPPED_STATUSES, order__shipped_at__date__range=(start, end)
    )
    sales = {
        row[sale_key]: row
        for row in sale_items.values(sale_key).annotate(
            quantity=Sum('quantity'),
            revenue=Sum(_money(F('sale_price') * _quantity('quantity'))),
            cost=Sum(_money(F('unit_cost') * _quantity('quantity'))),
        )
    }
    returns = CustomerReturn.objects.filter(
        order_item__order__status__in=Order.SHIPPED_STATUSES,
        order_item__order__shipped_at__date__range=(start, end),
    ).exclude(status__in=COUNTED_RETURN_STATUSES)
    returned = {
        row[return_key]: row
        for row in returns.values(return_key).annotate(
            quantity=Sum('quantity'),
            amount=Sum('refund_amount'),
            cost=Sum(_money(F('order_item__unit_cost') * _quantity('quantity'))),
        )
    }
    return sales, returned


def _sales_labels(report_type, keys):
    if report_type == SALES_BY_PART:
        return {pk: str(obj) for pk, obj in Part.objects.in_bulk(keys).items()}
    return {pk: str(obj) for pk, obj in Customer.objects.in_bulk(keys).items()}


def sales_report(report_type, start, end, with_costs):
    sales, returned = _sales_by(report_type, start, end)
    labels = _sales_labels(report_type, list(sales))
    name = _('Part') if report_type == SALES_BY_PART else _('Customer')
    report = Report(title=str(REPORT_TYPES[report_type][0]))
    report.columns = [name, _('Quantity'), _('Revenue')]
    if with_costs:
        report.columns += [_('Cost'), _('Profit'), _('Margin, %')]
    totals = [0, ZERO, ZERO, ZERO]
    lines = []
    for key, sale in sales.items():
        ret = returned.get(key, {})
        quantity = sale['quantity'] - (ret.get('quantity') or 0)
        revenue = (sale['revenue'] or ZERO) - (ret.get('amount') or ZERO)
        cost = (sale['cost'] or ZERO) - (ret.get('cost') or ZERO)
        lines.append((labels.get(key, str(key)), quantity, revenue, cost))
    lines.sort(key=lambda line: line[2], reverse=True)
    for label, quantity, revenue, cost in lines:
        profit = revenue - cost
        row = [label, quantity, revenue]
        totals[0] += quantity
        totals[1] += revenue
        totals[2] += cost
        totals[3] += profit
        if with_costs:
            row += [cost, profit, _margin(profit, revenue)]
        report.rows.append(row)
    report.totals = [_('Total'), totals[0], totals[1]]
    if with_costs:
        report.totals += [totals[2], totals[3], _margin(totals[3], totals[1])]
    return report


def suppliers_report(start, end):
    items = PurchaseItem.objects.filter(purchase__purchase_date__range=(start, end)).exclude(
        purchase__status=Purchase.Status.CANCELLED
    )
    purchased = {
        row['purchase__supplier']: row
        for row in items.values('purchase__supplier').annotate(
            purchases=Count('purchase', distinct=True),
            ordered=Sum(_money(F('purchase_price') * _quantity('quantity_ordered'))),
            received=Sum(_money(F('purchase_price') * _quantity('quantity_received'))),
        )
    }
    returned = {
        row['purchase_item__purchase__supplier']: row['amount']
        for row in SupplierReturn.objects.filter(return_date__range=(start, end))
        .exclude(status=SupplierReturn.Status.PLACED)
        .values('purchase_item__purchase__supplier')
        .annotate(amount=Sum('amount'))
    }
    suppliers = Supplier.objects.in_bulk(list(purchased))
    report = Report(title=str(REPORT_TYPES[SUPPLIERS][0]))
    report.columns = [
        _('Supplier'),
        _('Purchases'),
        _('Ordered sum'),
        _('Received sum'),
        _('Returned'),
        _('Payable now'),
    ]
    totals = [0, ZERO, ZERO, ZERO, ZERO]
    for key, row in sorted(purchased.items(), key=lambda pair: pair[1]['received'] or ZERO, reverse=True):
        supplier = suppliers[key]
        ordered = row['ordered'] or ZERO
        received = row['received'] or ZERO
        returns = returned.get(key) or ZERO
        payable = get_payable(supplier)
        totals[0] += row['purchases']
        totals[1] += ordered
        totals[2] += received
        totals[3] += returns
        totals[4] += payable
        report.rows.append([str(supplier), row['purchases'], ordered, received, returns, payable])
    report.totals = [_('Total'), totals[0], totals[1], totals[2], totals[3], totals[4]]
    return report


def customer_debt_report():
    customers = Customer.objects.filter(orders__status__in=Order.SHIPPED_STATUSES).distinct()
    report = Report(title=str(REPORT_TYPES[DEBT_CUSTOMERS][0]))
    report.columns = [_('Customer'), _('Debt'), _('Credit limit')]
    total = ZERO
    for customer in customers:
        debt = get_receivable(customer)
        if debt <= 0:
            continue
        total += debt
        report.rows.append([str(customer), debt, customer.credit_limit])
    report.rows.sort(key=lambda row: row[1], reverse=True)
    report.totals = [_('Total'), total, None]
    return report


def supplier_debt_report():
    suppliers = Supplier.objects.filter(purchases__status__in=PURCHASE_OPEN_STATUSES).distinct()
    report = Report(title=str(REPORT_TYPES[DEBT_SUPPLIERS][0]))
    report.columns = [_('Supplier'), _('Payable')]
    total = ZERO
    for supplier in suppliers:
        payable = get_payable(supplier)
        if payable <= 0:
            continue
        total += payable
        report.rows.append([str(supplier), payable])
    report.rows.sort(key=lambda row: row[1], reverse=True)
    report.totals = [_('Total'), total]
    return report


def build_report(report_type, start, end, with_costs):
    if report_type in SALES_GROUPS:
        return sales_report(report_type, start, end, with_costs)
    if report_type == SUPPLIERS:
        return suppliers_report(start, end)
    if report_type == DEBT_CUSTOMERS:
        return customer_debt_report()
    return supplier_debt_report()
