from django.contrib import admin

from core.admin import DocumentAdmin, NumberedAdmin, ReadOnlyTabularInline

from .models import CustomerPayment, CustomerRefund, SupplierPayment


@admin.register(CustomerPayment)
class CustomerPaymentAdmin(NumberedAdmin):
    list_display = ('number', 'paid_on', 'customer', 'order', 'amount', 'method')
    list_filter = ('method', 'paid_on')
    list_select_related = ('customer', 'customer__user', 'order')
    date_hierarchy = 'paid_on'
    search_fields = ('customer__company_name', 'customer__user__email', 'external_transaction_id')
    autocomplete_fields = ('customer', 'order')

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields += ['amount', 'external_transaction_id']
        return fields


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(NumberedAdmin):
    list_display = ('number', 'paid_on', 'supplier', 'purchase', 'amount')
    list_filter = ('supplier', 'paid_on')
    list_select_related = ('supplier', 'purchase')
    date_hierarchy = 'paid_on'
    search_fields = ('supplier__name',)
    autocomplete_fields = ('supplier', 'purchase')

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields.append('amount')
        return fields


@admin.register(CustomerRefund)
class CustomerRefundAdmin(DocumentAdmin):
    list_display = ('number', 'created_at', 'customer', 'order', 'amount', 'status', 'paid_on')
    list_filter = ('status', 'created_at')
    list_select_related = ('customer', 'customer__user', 'order')
    date_hierarchy = 'created_at'
    search_fields = ('customer__company_name', 'customer__user__email', 'customer__user__last_name')
    ordering = ('-created_at', '-id')
    readonly_fields = (
        'customer',
        'order',
        'amount',
        'reason',
        'status',
        'paid_on',
        'created_by',
        'created_at',
        'updated_at',
    )

    def has_add_permission(self, request):
        return False


class CustomerRefundInline(ReadOnlyTabularInline):
    model = CustomerRefund
    fields = ('number', 'created_at', 'amount', 'status', 'paid_on')
    readonly_fields = fields
