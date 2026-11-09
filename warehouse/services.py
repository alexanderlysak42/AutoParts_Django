from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import F
from django.utils.translation import gettext as _

from .models import LowStockNotification, Stock, StockMovement

CENT = Decimal('0.01')
COST_PLACES = Decimal('0.0001')


class InsufficientStock(Exception):
    def __init__(self, shortages):
        super().__init__(shortages)
        self.shortages = shortages


class WarehouseError(Exception):
    pass


def require_transaction(name):
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError(f'{name}() must run inside a transaction')


def lock_stock(part_ids):
    return {
        stock.part_id: stock
        for stock in Stock.objects.select_for_update().filter(part_id__in=part_ids).order_by('part_id')
    }


def lock_or_create_stock(part_ids):
    for part_id in part_ids:
        Stock.objects.get_or_create(part_id=part_id)
    return lock_stock(part_ids)


def reserve(quantities):
    require_transaction('reserve')
    stocks = lock_stock(quantities)
    shortages = {
        part_id: stocks[part_id].available if part_id in stocks else 0
        for part_id, quantity in quantities.items()
        if part_id not in stocks or stocks[part_id].available < quantity
    }
    if shortages:
        raise InsufficientStock(shortages)
    for part_id, quantity in quantities.items():
        Stock.objects.filter(pk=stocks[part_id].pk).update(reserved=F('reserved') + quantity)


def release(quantities):
    require_transaction('release')
    stocks = lock_stock(quantities)
    for part_id, quantity in quantities.items():
        stock = stocks.get(part_id)
        if stock is not None:
            Stock.objects.filter(pk=stock.pk).update(reserved=max(stock.reserved - quantity, 0))


def notify_if_low(stock):
    if stock.min_quantity and stock.quantity < stock.min_quantity:
        LowStockNotification.objects.get_or_create(
            part_id=stock.part_id,
            is_read=False,
            defaults={'quantity': stock.quantity, 'min_quantity': stock.min_quantity},
        )


def add_stock(stock, quantity, user, movement_type, unit_cost=None, **document):
    if unit_cost is not None:
        total = stock.average_cost * stock.quantity + unit_cost * quantity
        stock.average_cost = (total / (stock.quantity + quantity)).quantize(COST_PLACES, rounding=ROUND_HALF_UP)
    stock.quantity += quantity
    stock.save(update_fields=['quantity', 'average_cost'])
    return StockMovement.objects.create(
        part_id=stock.part_id, movement_type=movement_type, quantity=quantity, performed_by=user, **document
    )


def remove_stock(stock, quantity, user, movement_type, from_reserve=False, **document):
    free = stock.quantity if from_reserve else stock.available
    if quantity > free:
        raise WarehouseError(_('%(part)s: only %(available)d pcs. in stock.') % {'part': stock.part, 'available': free})
    stock.quantity -= quantity
    if from_reserve:
        stock.reserved = max(stock.reserved - quantity, 0)
    stock.save(update_fields=['quantity', 'reserved'])
    movement = StockMovement.objects.create(
        part_id=stock.part_id, movement_type=movement_type, quantity=-quantity, performed_by=user, **document
    )
    notify_if_low(stock)
    return movement


def receive_purchase(purchase, quantities, user, close=False):
    from purchasing.models import Purchase

    with transaction.atomic():
        purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
        if purchase.status not in (Purchase.Status.PLACED, Purchase.Status.PARTIALLY_RECEIVED):
            raise WarehouseError(_('Only placed purchases can be received.'))
        items = {item.pk: item for item in purchase.items.select_for_update().select_related('part')}
        errors = []
        for item_id, quantity in quantities.items():
            item = items.get(item_id)
            if item is None:
                errors.append(_('The item is not in this purchase.'))
            elif quantity < 0 or quantity > item.quantity_ordered - item.quantity_received:
                errors.append(
                    _('%(part)s: you can receive at most %(left)d pcs.')
                    % {'part': item.part, 'left': item.quantity_ordered - item.quantity_received}
                )
        if errors:
            raise WarehouseError(' '.join(errors))
        received = {item_id: quantity for item_id, quantity in quantities.items() if quantity}
        if not received and not close:
            raise WarehouseError(_('Enter the received quantity.'))
        stocks = lock_or_create_stock(sorted({items[item_id].part_id for item_id in received}))
        for item_id, quantity in sorted(received.items()):
            item = items[item_id]
            add_stock(
                stocks[item.part_id],
                quantity,
                user,
                StockMovement.Type.RECEIPT,
                unit_cost=item.purchase_price,
                purchase_item=item,
            )
            item.quantity_received += quantity
            item.save(update_fields=['quantity_received'])
        complete = all(item.quantity_received == item.quantity_ordered for item in items.values())
        purchase.status = Purchase.Status.RECEIVED if complete or close else Purchase.Status.PARTIALLY_RECEIVED
        purchase.save(update_fields=['status', 'updated_at'])
        stocks_after = lock_stock([item.part_id for item in items.values()])
        for stock in stocks_after.values():
            if stock.quantity >= stock.min_quantity:
                LowStockNotification.objects.filter(part_id=stock.part_id, is_read=False).update(is_read=True)
    return purchase


def ship_order_items(order, user):
    require_transaction('ship_order_items')
    items = list(order.items.select_related('part').order_by('id'))
    stocks = lock_stock(sorted({item.part_id for item in items}))
    for item in items:
        stock = stocks.get(item.part_id)
        if stock is None:
            raise WarehouseError(_('%(part)s: only %(available)d pcs. in stock.') % {'part': item.part, 'available': 0})
        item.unit_cost = stock.average_cost.quantize(CENT, rounding=ROUND_HALF_UP)
        item.save(update_fields=['unit_cost'])
        remove_stock(stock, item.quantity, user, StockMovement.Type.SHIPMENT, from_reserve=True, order_item=item)


def receive_customer_return(customer_return, user, is_defective=False):
    from orders.models import CustomerReturn

    with transaction.atomic():
        customer_return = (
            CustomerReturn.objects.select_for_update().select_related('order_item').get(pk=customer_return.pk)
        )
        if customer_return.status != CustomerReturn.Status.APPROVED:
            raise WarehouseError(
                _('Return %(number)s is not approved for receipt.') % {'number': customer_return.number}
            )
        if not is_defective:
            stock = lock_or_create_stock([customer_return.order_item.part_id])[customer_return.order_item.part_id]
            add_stock(
                stock,
                customer_return.quantity,
                user,
                StockMovement.Type.CUSTOMER_RETURN,
                unit_cost=customer_return.order_item.unit_cost,
                customer_return=customer_return,
            )
        customer_return.status = CustomerReturn.Status.RECEIVED
        customer_return.is_defective = is_defective
        customer_return.save(update_fields=['status', 'is_defective', 'updated_at'])
    return customer_return


def ship_supplier_return(supplier_return, user):
    from purchasing.models import SupplierReturn

    with transaction.atomic():
        supplier_return = (
            SupplierReturn.objects.select_for_update().select_related('purchase_item').get(pk=supplier_return.pk)
        )
        if supplier_return.status != SupplierReturn.Status.PLACED:
            raise WarehouseError(
                _('Supplier return %(number)s has already been shipped.') % {'number': supplier_return.number}
            )
        part_id = supplier_return.purchase_item.part_id
        stock = lock_stock([part_id]).get(part_id)
        if stock is None:
            raise WarehouseError(_('There is no stock for this part.'))
        remove_stock(
            stock, supplier_return.quantity, user, StockMovement.Type.SUPPLIER_RETURN, supplier_return=supplier_return
        )
        supplier_return.status = SupplierReturn.Status.SHIPPED
        supplier_return.save(update_fields=['status', 'updated_at'])
    return supplier_return
