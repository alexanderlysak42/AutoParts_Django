from collections import defaultdict

from django.db import transaction
from django.db.models import F

from warehouse.models import Stock

from .models import Purchase, PurchaseItem, SupplierOffer


def compare_offers(part):
    offers = list(
        SupplierOffer.objects.filter(part=part, supplier__is_active=True)
        .select_related('supplier')
        .order_by('purchase_price', 'supplier__name')
    )
    for index, offer in enumerate(offers):
        offer.is_best = index == 0
    return offers


def offer_price(supplier, part):
    return SupplierOffer.objects.filter(supplier=supplier, part=part).values_list('purchase_price', flat=True).first()


def shortage_queryset():
    return Stock.objects.filter(quantity__lt=F('min_quantity')).select_related('part')


def quantity_to_order(stock):
    return max(stock.min_quantity * 2 - stock.quantity, 1)


def create_shortage_purchases(stocks, user):
    by_supplier = defaultdict(list)
    skipped = []
    for stock in stocks:
        if stock.quantity >= stock.min_quantity:
            continue
        offers = compare_offers(stock.part)
        if not offers:
            skipped.append(stock.part)
            continue
        by_supplier[offers[0].supplier].append((stock, offers[0].purchase_price))
    purchases = []
    with transaction.atomic():
        for supplier, lines in sorted(by_supplier.items(), key=lambda pair: pair[0].name):
            purchase = Purchase.objects.create(supplier=supplier, created_by=user)
            PurchaseItem.objects.bulk_create(
                PurchaseItem(
                    purchase=purchase,
                    part_id=stock.part_id,
                    quantity_ordered=quantity_to_order(stock),
                    purchase_price=price,
                )
                for stock, price in lines
            )
            purchase.recalculate_total()
            purchases.append(purchase)
    return purchases, skipped
