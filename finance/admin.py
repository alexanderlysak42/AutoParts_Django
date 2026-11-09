from django import forms
from django.contrib import admin, messages
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _

from core.admin import DocumentAdmin, NumberedAdmin, ReadOnlyTabularInline
from orders.models import Order

from .models import CustomerPayment, CustomerRefund, SupplierPayment
from .payments import PaymentError, pay_refund, register_customer_payment, register_supplier_payment
from .services import get_purchase_balance


class CustomerPaymentForm(forms.ModelForm):
    class Meta:
        model = CustomerPayment
        fields = ('customer', 'order', 'paid_on', 'amount', 'method', 'external_transaction_id')

    def clean(self):
        cleaned_data = super().clean()
        customer = cleaned_data.get('customer')
        order = cleaned_data.get('order')
        amount = cleaned_data.get('amount')
        if amount is not None and amount <= 0:
            self.add_error('amount', _('The payment amount must be greater than zero.'))
        if order is not None and customer is not None and order.customer_id != customer.pk:
            self.add_error('order', _('The order belongs to another customer.'))
        if order is not None and order.status == Order.Status.CANCELLED:
            self.add_error('order', _('The order is cancelled.'))
        return cleaned_data


class SupplierPaymentForm(forms.ModelForm):
    class Meta:
        model = SupplierPayment
        fields = ('purchase', 'paid_on', 'amount', 'method')

    def clean(self):
        cleaned_data = super().clean()
        purchase = cleaned_data.get('purchase')
        amount = cleaned_data.get('amount')
        if purchase is None or amount is None:
            return cleaned_data
        if amount <= 0:
            self.add_error('amount', _('The payment amount must be greater than zero.'))
        elif purchase.status in (purchase.Status.DRAFT, purchase.Status.CANCELLED):
            self.add_error('purchase', _('Only placed purchases can be paid.'))
        else:
            limit = get_purchase_balance(purchase).payable_limit
            if amount > limit:
                self.add_error('amount', _('The amount due for this purchase is %(limit)s UAH.') % {'limit': limit})
        return cleaned_data


def adopt(obj, created):
    obj.__dict__.update({key: value for key, value in created.__dict__.items() if not key.startswith('_')})
    obj._state.adding = False


@admin.register(CustomerPayment)
class CustomerPaymentAdmin(NumberedAdmin):
    form = CustomerPaymentForm
    list_display = ('number', 'paid_on', 'customer', 'order', 'amount', 'method')
    list_filter = ('method', 'paid_on')
    list_select_related = ('customer', 'customer__user', 'order')
    date_hierarchy = 'paid_on'
    search_fields = ('customer__company_name', 'customer__user__email', 'external_transaction_id')
    autocomplete_fields = ('customer', 'order')

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields += ['customer', 'order', 'amount', 'method', 'paid_on', 'external_transaction_id']
        return fields

    def save_model(self, request, obj, form, change):
        if change:
            return super().save_model(request, obj, form, change)
        data = form.cleaned_data
        payments = register_customer_payment(
            data['customer'],
            data['amount'],
            data['method'],
            request.user,
            orders=[data['order']] if data.get('order') else [],
            paid_on=data['paid_on'],
            external_transaction_id=data.get('external_transaction_id', ''),
        )
        adopt(obj, payments[0])
        if len(payments) > 1 or payments[0].order_id is None:
            advance = sum((payment.amount for payment in payments if payment.order_id is None), 0)
            self.message_user(
                request,
                gettext('Advance recorded: %(amount)s UAH.') % {'amount': f'{advance:.2f}'},
                messages.INFO,
            )

    def log_addition(self, request, obj, message):
        return None


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(NumberedAdmin):
    form = SupplierPaymentForm
    list_display = ('number', 'paid_on', 'supplier', 'purchase', 'amount', 'method')
    list_filter = ('supplier', 'paid_on')
    list_select_related = ('supplier', 'purchase')
    date_hierarchy = 'paid_on'
    search_fields = ('supplier__name',)
    autocomplete_fields = ('purchase',)

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields += ['purchase', 'amount', 'method', 'paid_on']
        return fields

    def save_model(self, request, obj, form, change):
        if change:
            return super().save_model(request, obj, form, change)
        data = form.cleaned_data
        try:
            payment = register_supplier_payment(
                data['purchase'], data['amount'], data['method'], request.user, paid_on=data['paid_on']
            )
        except PaymentError as error:
            raise forms.ValidationError(str(error)) from error
        adopt(obj, payment)

    def log_addition(self, request, obj, message):
        return None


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

    actions = ('mark_paid_out',)

    def has_add_permission(self, request):
        return False

    @admin.action(description=_('Mark selected refunds as paid out'), permissions=['change'])
    def mark_paid_out(self, request, queryset):
        paid = 0
        for refund in queryset:
            try:
                pay_refund(refund, request.user)
            except PaymentError as error:
                self.message_user(request, str(error), messages.WARNING)
                continue
            paid += 1
        if paid:
            self.message_user(
                request,
                ngettext('%(count)d refund paid out.', '%(count)d refunds paid out.', paid) % {'count': paid},
                messages.SUCCESS,
            )


class CustomerRefundInline(ReadOnlyTabularInline):
    model = CustomerRefund
    fields = ('number', 'created_at', 'amount', 'status', 'paid_on')
    readonly_fields = fields
