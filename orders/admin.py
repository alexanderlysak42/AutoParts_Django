from django.contrib import admin
from unfold.admin import TabularInline

from core.admin import ModelAdmin

from .models import CustomerReturn, Order, OrderItem


class OrderItemInline(TabularInline):
    model = OrderItem
    extra = 0
    autocomplete_fields = ('part',)
    readonly_fields = ('unit_cost',)


@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_display = ('__str__', 'customer', 'status', 'payment_method', 'total')
    list_filter = ('status', 'payment_method', 'delivery_method')
    list_select_related = ('customer', 'customer__user')
    date_hierarchy = 'ordered_at'
    search_fields = ('id', 'customer__company_name', 'customer__user__email', 'waybill_number')
    autocomplete_fields = ('customer',)
    inlines = (OrderItemInline,)


@admin.register(CustomerReturn)
class CustomerReturnAdmin(ModelAdmin):
    list_display = ('__str__', 'return_date', 'reason', 'refund_amount', 'status', 'is_defective')
    list_filter = ('status', 'reason', 'is_defective')
    raw_id_fields = ('order_item',)
