from django.contrib import admin
from unfold.admin import TabularInline

from core.admin import ModelAdmin

from .models import PriceGroup, WholesalePrice


class WholesalePriceInline(TabularInline):
    model = WholesalePrice
    extra = 0
    autocomplete_fields = ('part',)


@admin.register(PriceGroup)
class PriceGroupAdmin(ModelAdmin):
    list_display = ('name', 'discount_percent')
    search_fields = ('name',)
    inlines = (WholesalePriceInline,)


@admin.register(WholesalePrice)
class WholesalePriceAdmin(ModelAdmin):
    list_display = ('part', 'price_group', 'price')
    list_filter = ('price_group',)
    search_fields = ('part__sku', 'part__name')
    autocomplete_fields = ('part', 'price_group')
