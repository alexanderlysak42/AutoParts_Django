from django.contrib import admin
from unfold.admin import TabularInline

from core.admin import ModelAdmin

from .models import Purchase, PurchaseItem, Supplier, SupplierOffer, SupplierReturn


class SupplierOfferInline(TabularInline):
    model = SupplierOffer
    extra = 0
    autocomplete_fields = ('part',)


@admin.register(Supplier)
class SupplierAdmin(ModelAdmin):
    list_display = ('name', 'edrpou', 'phone', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'edrpou')
    inlines = (SupplierOfferInline,)


@admin.register(SupplierOffer)
class SupplierOfferAdmin(ModelAdmin):
    list_display = ('part', 'supplier', 'purchase_price')
    list_filter = ('supplier',)
    list_select_related = ('part', 'supplier')
    search_fields = ('part__sku', 'part__name', 'supplier__name')
    autocomplete_fields = ('supplier', 'part')


class PurchaseItemInline(TabularInline):
    model = PurchaseItem
    extra = 0
    autocomplete_fields = ('part',)


@admin.register(Purchase)
class PurchaseAdmin(ModelAdmin):
    list_display = ('__str__', 'supplier', 'status', 'total', 'created_by')
    list_filter = ('status', 'supplier')
    list_select_related = ('supplier', 'created_by')
    date_hierarchy = 'purchase_date'
    search_fields = ('id', 'supplier__name')
    autocomplete_fields = ('supplier', 'created_by')
    inlines = (PurchaseItemInline,)


@admin.register(SupplierReturn)
class SupplierReturnAdmin(ModelAdmin):
    list_display = ('__str__', 'return_date', 'reason', 'amount', 'status')
    list_filter = ('status', 'reason')
    raw_id_fields = ('purchase_item',)
