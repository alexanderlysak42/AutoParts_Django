from django.contrib import admin

from core.admin import ModelAdmin

from .models import CustomerPayment, SupplierPayment


@admin.register(CustomerPayment)
class CustomerPaymentAdmin(ModelAdmin):
    allow_bulk_delete = False
    list_display = ('paid_on', 'customer', 'order', 'amount', 'method')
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
class SupplierPaymentAdmin(ModelAdmin):
    allow_bulk_delete = False
    list_display = ('paid_on', 'supplier', 'purchase', 'amount')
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
