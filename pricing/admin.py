from django.contrib import admin
from django.db.models import Count
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline

from core.admin import ModelAdmin

from .models import PriceGroup, WholesalePrice


class WholesalePriceInline(TabularInline):
    model = WholesalePrice
    extra = 0
    autocomplete_fields = ('part',)


@admin.register(PriceGroup)
class PriceGroupAdmin(ModelAdmin):
    list_display = ('name', 'discount_percent', 'customers_count')
    search_fields = ('name',)
    ordering = ('name',)
    inlines = (WholesalePriceInline,)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(customers_count=Count('customers', distinct=True))

    @admin.display(description=_('customers'), ordering='customers_count')
    def customers_count(self, obj):
        return obj.customers_count


@admin.register(WholesalePrice)
class WholesalePriceAdmin(ModelAdmin):
    list_display = ('part', 'price_group', 'price')
    list_filter = ('price_group',)
    list_select_related = ('part', 'price_group')
    search_fields = ('part__sku', 'part__sku_normalized', 'part__name')
    autocomplete_fields = ('part', 'price_group')
