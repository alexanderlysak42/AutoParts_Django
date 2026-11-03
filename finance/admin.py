from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import CustomerPayment, SupplierPayment


@admin.register(CustomerPayment)
class CustomerPaymentAdmin(ModelAdmin):
    list_display = ('paid_on', 'customer', 'order', 'amount', 'method')
    list_filter = ('method',)
    list_select_related = ('customer', 'customer__user', 'order')
    date_hierarchy = 'paid_on'
    search_fields = ('customer__company_name', 'customer__user__email', 'external_transaction_id')
    autocomplete_fields = ('customer', 'order')


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(ModelAdmin):
    list_display = ('paid_on', 'supplier', 'purchase', 'amount')
    list_filter = ('supplier',)
    list_select_related = ('supplier', 'purchase')
    date_hierarchy = 'paid_on'
    search_fields = ('supplier__name',)
    autocomplete_fields = ('supplier', 'purchase')
