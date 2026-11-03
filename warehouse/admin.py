from django.contrib import admin
from django.db.models import F
from django.utils.translation import gettext_lazy as _

from core.admin import ModelAdmin

from .models import Stock, StockMovement


class BelowMinimumFilter(admin.SimpleListFilter):
    title = _('Below minimum')
    parameter_name = 'below_minimum'

    def lookups(self, request, model_admin):
        return (('yes', _('Yes')), ('no', _('No')))

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(quantity__lt=F('min_quantity'))
        if self.value() == 'no':
            return queryset.filter(quantity__gte=F('min_quantity'))
        return queryset


@admin.register(Stock)
class StockAdmin(ModelAdmin):
    list_display = ('part', 'quantity', 'reserved', 'available', 'min_quantity', 'average_cost', 'is_below_minimum')
    list_filter = (BelowMinimumFilter,)
    list_select_related = ('part',)
    search_fields = ('part__sku', 'part__sku_normalized', 'part__name')
    ordering = ('part__name',)
    fields = ('part', 'quantity', 'reserved', 'available', 'min_quantity', 'average_cost')
    readonly_fields = ('part', 'quantity', 'reserved', 'available', 'average_cost')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description=_('available'))
    def available(self, obj):
        return obj.available

    @admin.display(boolean=True, description=_('Below minimum'))
    def is_below_minimum(self, obj):
        return obj.is_below_minimum


@admin.register(StockMovement)
class StockMovementAdmin(ModelAdmin):
    list_display = ('moved_at', 'part', 'movement_type', 'quantity', 'document', 'performed_by')
    list_filter = ('movement_type', 'moved_at')
    list_select_related = (
        'part',
        'performed_by',
        'purchase_item__purchase',
        'order_item__order',
        'customer_return__order_item__order',
        'supplier_return__purchase_item__purchase',
    )
    date_hierarchy = 'moved_at'
    search_fields = ('part__sku', 'part__sku_normalized', 'part__name')

    @admin.display(description=_('document'))
    def document(self, obj):
        if obj.purchase_item_id:
            return obj.purchase_item.purchase.number
        if obj.order_item_id:
            return obj.order_item.order.number
        if obj.customer_return_id:
            return obj.customer_return.order_item.order.number
        if obj.supplier_return_id:
            return obj.supplier_return.purchase_item.purchase.number
        return ''

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
