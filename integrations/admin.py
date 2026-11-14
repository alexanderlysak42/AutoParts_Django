from django.contrib import admin

from core.admin import ModelAdmin

from .models import PaymentTransaction


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(ModelAdmin):
    list_display = ('reference', 'order', 'amount', 'status', 'provider', 'payment', 'created_at')
    list_filter = ('status', 'provider', 'created_at')
    list_select_related = ('order', 'payment')
    search_fields = ('reference', 'external_id', 'order__customer__user__email', 'order__customer__company_name')
    date_hierarchy = 'created_at'
    readonly_fields = (
        'order',
        'provider',
        'reference',
        'amount',
        'status',
        'external_id',
        'payment',
        'error',
        'payload',
        'created_at',
        'updated_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
