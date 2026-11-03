from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline

from core.admin import DocumentAdmin, ReadOnlyTabularInline
from finance.models import CustomerPayment
from pricing.services import get_sale_price

from .models import CustomerReturn, Order, OrderItem


class OrderItemInline(TabularInline):
    model = OrderItem
    extra = 0
    autocomplete_fields = ('part',)
    fields = ('part', 'quantity', 'sale_price', 'unit_cost', 'line_total')
    readonly_fields = ('sale_price', 'unit_cost', 'line_total')

    def is_editable(self, obj):
        return obj is None or obj.status == Order.Status.NEW

    def get_readonly_fields(self, request, obj=None):
        if self.is_editable(obj):
            return self.readonly_fields
        return self.fields

    def has_add_permission(self, request, obj=None):
        return self.is_editable(obj) and super().has_add_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self.is_editable(obj) and super().has_delete_permission(request, obj)

    @admin.display(description=_('line total'))
    def line_total(self, obj):
        return obj.line_total


class CustomerPaymentInline(ReadOnlyTabularInline):
    model = CustomerPayment
    fields = ('paid_on', 'amount', 'method', 'external_transaction_id')
    readonly_fields = fields


@admin.register(Order)
class OrderAdmin(DocumentAdmin):
    list_display = ('number', 'ordered_at', 'customer', 'status', 'payment_method', 'delivery_method', 'total')
    list_filter = ('status', 'payment_method', 'delivery_method', 'ordered_at')
    list_select_related = ('customer', 'customer__user')
    date_hierarchy = 'ordered_at'
    search_fields = ('customer__company_name', 'customer__user__email', 'customer__user__last_name', 'waybill_number')
    autocomplete_fields = ('customer',)
    readonly_fields = ('status', 'total', 'created_at', 'updated_at')
    inlines = (OrderItemInline, CustomerPaymentInline)
    actions = ('mark_confirmed', 'mark_cancelled')

    def save_formset(self, request, form, formset, change):
        if formset.model is OrderItem:
            customer = form.instance.customer
            for item_form in formset.forms:
                if not item_form.has_changed() or item_form.cleaned_data.get('DELETE'):
                    continue
                item = item_form.instance
                if item.sale_price is None or 'part' in item_form.changed_data:
                    item.sale_price = get_sale_price(item.part, customer)
        super().save_formset(request, form, formset, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recalculate_total()

    @admin.action(description=_('Confirm selected orders'), permissions=['change'])
    def mark_confirmed(self, request, queryset):
        self.change_status(request, queryset, Order.Status.CONFIRMED)

    @admin.action(description=_('Cancel selected orders'), permissions=['change'])
    def mark_cancelled(self, request, queryset):
        self.change_status(request, queryset, Order.Status.CANCELLED)


@admin.register(CustomerReturn)
class CustomerReturnAdmin(DocumentAdmin):
    list_display = ('__str__', 'return_date', 'reason', 'quantity', 'refund_amount', 'status', 'is_defective')
    list_filter = ('status', 'reason', 'is_defective', 'return_date')
    list_select_related = ('order_item__order', 'order_item__part')
    search_fields = ('order_item__part__sku', 'order_item__part__name', 'order_item__order__customer__user__email')
    ordering = ('-return_date', '-id')
    raw_id_fields = ('order_item',)
    readonly_fields = ('status', 'created_at', 'updated_at')
    actions = ('mark_approved', 'mark_rejected')

    @admin.action(description=_('Approve selected returns'), permissions=['change'])
    def mark_approved(self, request, queryset):
        self.change_status(request, queryset, CustomerReturn.Status.APPROVED)

    @admin.action(description=_('Reject selected returns'), permissions=['change'])
    def mark_rejected(self, request, queryset):
        self.change_status(request, queryset, CustomerReturn.Status.REJECTED)
