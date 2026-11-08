from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.template.response import TemplateResponse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from core.admin import DocumentAdmin, ReadOnlyTabularInline
from finance.models import CustomerPayment

from .forms import CancelOrderForm
from .models import CustomerReturn, Order, OrderItem, OrderStatusChange
from .services import StatusChangeError, change_order_status


class OrderItemInline(ReadOnlyTabularInline):
    model = OrderItem
    show_change_link = False
    fields = ('part', 'quantity', 'sale_price', 'unit_cost', 'line_total')
    readonly_fields = fields

    @admin.display(description=_('line total'))
    def line_total(self, obj):
        return obj.line_total


class OrderStatusChangeInline(ReadOnlyTabularInline):
    model = OrderStatusChange
    show_change_link = False
    fields = ('changed_at', 'status', 'changed_by', 'comment')
    readonly_fields = fields


class CustomerPaymentInline(ReadOnlyTabularInline):
    model = CustomerPayment
    fields = ('number', 'paid_on', 'amount', 'method', 'external_transaction_id')
    readonly_fields = fields


@admin.register(Order)
class OrderAdmin(DocumentAdmin):
    list_display = ('number', 'ordered_at', 'customer', 'status_label', 'payment_method', 'delivery_method', 'total')
    list_filter = ('status', 'payment_method', 'delivery_method', 'ordered_at')
    list_select_related = ('customer', 'customer__user', 'payment_method', 'delivery_method')
    date_hierarchy = 'ordered_at'
    search_fields = ('customer__company_name', 'customer__user__email', 'customer__user__last_name', 'waybill_number')
    autocomplete_fields = ('customer',)
    readonly_fields = (
        'customer',
        'status_label',
        'payment_method',
        'delivery_city',
        'delivery_city_ref',
        'delivery_cost',
        'total',
        'shipped_at',
        'created_at',
        'updated_at',
    )
    inlines = (OrderItemInline, OrderStatusChangeInline, CustomerPaymentInline)
    actions = ('mark_confirmed', 'mark_cancelled')

    def has_add_permission(self, request):
        return False

    @admin.display(description=_('status'), ordering='status')
    def status_label(self, obj):
        return obj.status_label

    def apply_status(self, request, queryset, status, reason=''):
        changed = skipped = 0
        for order in queryset:
            try:
                change_order_status(order, status, request.user, reason)
            except StatusChangeError:
                skipped += 1
                continue
            changed += 1
        self.report_status_change(request, changed, skipped)

    @admin.action(description=_('Confirm selected orders'), permissions=['change'])
    def mark_confirmed(self, request, queryset):
        self.apply_status(request, queryset, Order.Status.CONFIRMED)

    @admin.action(description=_('Cancel selected orders'), permissions=['change'])
    def mark_cancelled(self, request, queryset):
        form = CancelOrderForm(request.POST if 'apply' in request.POST else None)
        if form.is_bound and form.is_valid():
            self.apply_status(request, queryset, Order.Status.CANCELLED, form.cleaned_data['reason'])
            return None
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': gettext('Cancel orders'),
            'orders': queryset,
            'form': form,
            'action_checkbox_name': ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, 'admin/orders/order/cancel.html', context)


@admin.register(CustomerReturn)
class CustomerReturnAdmin(DocumentAdmin):
    list_display = (
        'number',
        'order_number',
        'part',
        'return_date',
        'reason',
        'quantity',
        'refund_amount',
        'status',
        'is_defective',
    )
    list_filter = ('status', 'reason', 'is_defective', 'return_date')
    list_select_related = ('order_item__order', 'order_item__part', 'reason')
    search_fields = ('order_item__part__sku', 'order_item__part__name', 'order_item__order__customer__user__email')
    ordering = ('-return_date', '-id')
    raw_id_fields = ('order_item',)
    readonly_fields = ('status', 'comment', 'created_at', 'updated_at')
    actions = ('mark_approved', 'mark_rejected')

    @admin.display(description=_('order'), ordering='order_item__order')
    def order_number(self, obj):
        return obj.order_item.order.number

    @admin.display(description=_('part'), ordering='order_item__part__name')
    def part(self, obj):
        return obj.order_item.part

    @admin.action(description=_('Approve selected returns'), permissions=['change'])
    def mark_approved(self, request, queryset):
        self.change_status(request, queryset, CustomerReturn.Status.APPROVED)

    @admin.action(description=_('Reject selected returns'), permissions=['change'])
    def mark_rejected(self, request, queryset):
        self.change_status(request, queryset, CustomerReturn.Status.REJECTED)
