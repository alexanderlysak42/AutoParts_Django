from django.contrib import admin
from django.db.models import F
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline

from catalog.models import Part
from core.admin import ModelAdmin, ReadOnlyTabularInline
from pricing.models import WholesalePrice
from purchasing.models import SupplierOffer
from warehouse.models import Stock


class WholesalePriceInline(TabularInline):
    model = WholesalePrice
    extra = 0
    autocomplete_fields = ('price_group',)


class SupplierOfferInline(TabularInline):
    model = SupplierOffer
    extra = 0
    autocomplete_fields = ('supplier',)


class StockInline(ReadOnlyTabularInline):
    model = Stock
    fields = ('quantity', 'min_quantity', 'average_cost')
    readonly_fields = fields


@admin.register(Part)
class PartAdmin(ModelAdmin):
    list_display = ('sku', 'name', 'manufacturer', 'retail_price', 'stock_quantity', 'is_active')
    list_display_links = ('sku', 'name')
    list_filter = ('is_active', 'manufacturer')
    search_fields = ('sku', 'sku_normalized', 'name', 'manufacturer')
    ordering = ('name',)
    readonly_fields = ('sku_normalized',)
    inlines = (StockInline, WholesalePriceInline, SupplierOfferInline)
    actions = ('make_active', 'make_inactive')

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(stock_quantity=F('stock__quantity'))

    @admin.display(description=_('in stock'), ordering='stock_quantity')
    def stock_quantity(self, obj):
        return obj.stock_quantity

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        Stock.objects.get_or_create(part=obj)

    @admin.action(description=_('Mark selected as active'), permissions=['change'])
    def make_active(self, request, queryset):
        self.set_active(request, queryset, True)

    @admin.action(description=_('Mark selected as inactive'), permissions=['change'])
    def make_inactive(self, request, queryset):
        self.set_active(request, queryset, False)
