from django.db import transaction
from django.db.models import F

from .models import Stock


class InsufficientStock(Exception):
    def __init__(self, shortages):
        super().__init__(shortages)
        self.shortages = shortages


def lock_stock(part_ids):
    return {
        stock.part_id: stock
        for stock in Stock.objects.select_for_update().filter(part_id__in=part_ids).order_by('part_id')
    }


def reserve(quantities):
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError('reserve() must run inside a transaction')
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
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError('release() must run inside a transaction')
    stocks = lock_stock(quantities)
    for part_id, quantity in quantities.items():
        stock = stocks.get(part_id)
        if stock is not None:
            Stock.objects.filter(pk=stock.pk).update(reserved=max(stock.reserved - quantity, 0))
