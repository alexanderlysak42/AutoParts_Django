from django import forms
from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from core.admin import ModelAdmin, ReadOnlyTabularInline
from core.forms import PhoneNormalizeMixin
from finance.models import CustomerPayment
from orders.models import Order

from .models import Customer

CREDIT_FIELDS = ('credit_limit', 'payment_delay_days')


class OrderInline(ReadOnlyTabularInline):
    model = Order
    fields = ('ordered_at', 'status', 'payment_method', 'total')
    readonly_fields = fields
    per_page = 10


class CustomerPaymentInline(ReadOnlyTabularInline):
    model = CustomerPayment
    fields = ('number', 'paid_on', 'order', 'amount', 'method')
    readonly_fields = fields
    per_page = 10


class CustomerForm(PhoneNormalizeMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = (
            'user',
            'type',
            'company_name',
            'edrpou',
            'contact_person',
            'phone',
            'delivery_address',
            'middle_name',
            'price_group',
            'credit_limit',
            'payment_delay_days',
        )


@admin.register(Customer)
class CustomerAdmin(ModelAdmin):
    form = CustomerForm
    list_display = ('__str__', 'type', 'email', 'phone', 'price_group', 'credit_limit', 'payment_delay_days')
    list_filter = ('type', 'price_group')
    list_select_related = ('user', 'price_group')
    search_fields = ('company_name', 'edrpou', 'phone', 'user__email', 'user__last_name')
    ordering = ('company_name', 'user__last_name')
    autocomplete_fields = ('user', 'price_group')
    inlines = (OrderInline, CustomerPaymentInline)

    @admin.display(description=_('e-mail'), ordering='user__email')
    def email(self, obj):
        return obj.user.email

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if not request.user.has_perm('customers.manage_credit_customer'):
            fields += CREDIT_FIELDS
        return fields
