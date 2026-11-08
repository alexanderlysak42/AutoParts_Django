from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.template.response import TemplateResponse
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _

from core.admin import ModelAdmin, ReadOnlyTabularInline
from core.forms import PhoneNormalizeMixin
from finance.admin import CustomerRefundInline
from finance.models import CustomerPayment
from finance.services import get_customer_finance
from orders.models import Order

from .forms import PriceGroupForm
from .models import Customer

CREDIT_FIELDS = ('credit_limit', 'payment_delay_days')
REQUISITE_FIELDS = ('user', 'type', 'edrpou')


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


class CustomerRefundListInline(CustomerRefundInline):
    fields = ('number', 'created_at', 'order', 'amount', 'status', 'paid_on')
    readonly_fields = fields
    per_page = 10


@admin.register(Customer)
class CustomerAdmin(ModelAdmin):
    form = CustomerForm
    list_display = ('__str__', 'type', 'email', 'phone', 'price_group', 'credit_limit', 'payment_delay_days')
    list_filter = ('type', 'price_group')
    list_select_related = ('user', 'price_group')
    search_fields = ('company_name', 'edrpou', 'phone', 'user__email', 'user__last_name')
    ordering = ('company_name', 'user__last_name')
    autocomplete_fields = ('user', 'price_group')
    inlines = (OrderInline, CustomerPaymentInline, CustomerRefundListInline)
    actions = ('assign_price_group',)
    change_form_before_template = 'admin/customers/customer/finance.html'

    @admin.display(description=_('e-mail'), ordering='user__email')
    def email(self, obj):
        return obj.user.email

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if not request.user.has_perm('customers.manage_credit_customer'):
            fields += CREDIT_FIELDS
        if obj is not None and not request.user.has_perm('customers.add_customer'):
            fields += REQUISITE_FIELDS
        return fields

    def get_autocomplete_fields(self, request):
        fields = super().get_autocomplete_fields(request)
        if not request.user.has_perm('customers.add_customer'):
            fields = tuple(name for name in fields if name not in REQUISITE_FIELDS)
        return fields

    def change_view(self, request, object_id, form_url='', extra_context=None):
        customer = self.get_object(request, object_id)
        if customer is not None and customer.type == Customer.Type.COMPANY:
            extra_context = {**(extra_context or {}), 'customer_finance': get_customer_finance(customer)}
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.action(description=_('Assign price group'), permissions=['change'])
    def assign_price_group(self, request, queryset):
        form = PriceGroupForm(request.POST if 'apply' in request.POST else None)
        if form.is_bound and form.is_valid():
            group = form.cleaned_data['price_group']
            companies = list(queryset.filter(type=Customer.Type.COMPANY))
            skipped = queryset.exclude(type=Customer.Type.COMPANY).count()
            for customer in companies:
                customer.price_group = group
                customer.save(update_fields=['price_group'])
                self.log_change(request, customer, [{'changed': {'fields': ['price_group']}}])
            if companies:
                self.message_user(
                    request,
                    ngettext(
                        'Price group assigned to %(count)d company.',
                        'Price group assigned to %(count)d companies.',
                        len(companies),
                    )
                    % {'count': len(companies)},
                    messages.SUCCESS,
                )
            if skipped:
                self.message_user(
                    request,
                    ngettext(
                        '%(count)d individual skipped: a price group can only be assigned to a company.',
                        '%(count)d individuals skipped: a price group can only be assigned to a company.',
                        skipped,
                    )
                    % {'count': skipped},
                    messages.WARNING,
                )
            return None
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': gettext('Assign price group'),
            'customers': queryset,
            'form': form,
            'action_checkbox_name': ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, 'admin/customers/customer/price_group.html', context)
