from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin

from .models import Stock, StockMovement


@admin.register(Stock)
class StockAdmin(ModelAdmin):
    list_display = ('part', 'quantity', 'min_quantity', 'average_cost', 'is_below_minimum')
    list_select_related = ('part',)
    search_fields = ('part__sku', 'part__name')
    autocomplete_fields = ('part',)

    @admin.display(boolean=True, description=_('Below minimum'))
    def is_below_minimum(self, obj):
        return obj.is_below_minimum


@admin.register(StockMovement)
class StockMovementAdmin(ModelAdmin):
    list_display = ('moved_at', 'part', 'movement_type', 'quantity', 'performed_by')
    list_filter = ('movement_type',)
    list_select_related = ('part', 'performed_by')
    date_hierarchy = 'moved_at'
    search_fields = ('part__sku', 'part__name')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
