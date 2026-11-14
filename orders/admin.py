from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.exceptions import PermissionDenied
from django.db.models import Count, DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.text import Truncator
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from accounts.roles import SALES_MANAGER
from core.admin import DocumentAdmin, ReadOnlyTabularInline
from finance.admin import CustomerRefundInline
from finance.models import CustomerPayment
from finance.payments import PaymentError, register_customer_payment
from integrations import delivery
from integrations.services import WaybillError, create_waybill
from warehouse.services import WarehouseError, receive_customer_return

from .forms import CancelOrderForm, RegisterPaymentForm, RejectReturnForm
from .models import CustomerReturn, Order, OrderItem, OrderStatusChange
from .selectors import (
    AWAITING_PAYMENT,
    NEEDS_PROCESSING,
    QUEUES,
    TO_ASSEMBLE,
    TO_SHIP,
    confirmation_check,
    refund_preview,
)
from .services import (
    ReturnReviewError,
    StatusChangeError,
    change_order_status,
    return_deadline,
    returned_quantities,
    review_return,
)

MONEY = DecimalField(max_digits=12, decimal_places=2)


def is_sales_manager(request):
    return request.user.groups.filter(name=SALES_MANAGER).exists()


class DefaultChoiceFilter(admin.SimpleListFilter):
    ALL = 'all'
    default = None

    def default_value(self, request):
        return self.default if is_sales_manager(request) and not request.GET.get('q') else None

    def __init__(self, request, params, model, model_admin):
        super().__init__(request, params, model, model_admin)
        if self.used_parameters.get(self.parameter_name) is None:
            default = self.default_value(request)
            if default is not None:
                self.used_parameters[self.parameter_name] = default

    def choices(self, changelist):
        for lookup, title in self.lookup_choices:
            yield {
                'selected': self.value() == str(lookup) or (self.value() is None and lookup == self.ALL),
                'query_string': changelist.get_query_string({self.parameter_name: lookup}),
                'display': title,
            }


class QueueFilter(DefaultChoiceFilter):
    title = _('queue')
    parameter_name = 'queue'
    default = NEEDS_PROCESSING

    def lookups(self, request, model_admin):
        return (
            (NEEDS_PROCESSING, _('Needs processing')),
            (AWAITING_PAYMENT, _('Awaiting payment')),
            (TO_ASSEMBLE, _('To assemble')),
            (TO_SHIP, _('To ship')),
            (self.ALL, _('All')),
        )

    def queryset(self, request, queryset):
        condition = QUEUES.get(self.value())
        return queryset.filter(condition) if condition is not None else queryset


class ReturnStatusFilter(DefaultChoiceFilter):
    title = _('status')
    parameter_name = 'review'
    default = CustomerReturn.Status.REQUESTED

    def lookups(self, request, model_admin):
        return (*CustomerReturn.Status.choices, (self.ALL, _('All')))

    def queryset(self, request, queryset):
        if self.value() in CustomerReturn.Status.values:
            return queryset.filter(status=self.value())
        return queryset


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
    list_display = (
        'number',
        'ordered_at',
        'customer',
        'customer_type',
        'payment_method',
        'status_label',
        'total',
        'paid_amount',
        'items_count',
    )
    list_filter = (
        QueueFilter,
        'status',
        'payment_method',
        'delivery_method',
        'customer__type',
        'customer__price_group',
        'ordered_at',
    )
    list_select_related = ('customer', 'customer__user', 'payment_method', 'delivery_method')
    date_hierarchy = 'ordered_at'
    search_fields = (
        'customer__company_name',
        'customer__user__email',
        'customer__user__last_name',
        'customer__phone',
        'contact_phone',
        'waybill_number',
    )
    autocomplete_fields = ('customer',)
    readonly_fields = (
        'customer',
        'status_label',
        'payment_method',
        'delivery_city',
        'delivery_city_ref',
        'delivery_warehouse',
        'delivery_warehouse_ref',
        'waybill_ref',
        'delivery_cost',
        'total',
        'shipped_at',
        'created_at',
        'updated_at',
    )
    inlines = (OrderItemInline, OrderStatusChangeInline, CustomerPaymentInline, CustomerRefundInline)
    actions = (
        'mark_confirmed',
        'mark_cancelled',
        'mark_assembled',
        'create_waybills',
        'mark_shipped',
        'register_payment',
    )
    change_form_before_template = 'admin/orders/order/processing.html'

    def has_add_permission(self, request):
        return False

    def has_ship_permission(self, request):
        return request.user.has_perm('orders.ship_order')

    def has_pay_permission(self, request):
        return request.user.has_perm('finance.add_customerpayment')

    @admin.action(description=_('Register payment for selected orders'), permissions=['pay'])
    def register_payment(self, request, queryset):
        orders = list(queryset.select_related('customer').order_by('ordered_at', 'id'))
        customers = {order.customer_id for order in orders}
        if len(customers) != 1:
            self.message_user(request, gettext('Select orders of one customer.'), messages.ERROR)
            return None
        due = sum((max(order.total - order.paid_total, 0) for order in orders), 0)
        form = RegisterPaymentForm(request.POST if 'apply' in request.POST else None, initial={'amount': due})
        if form.is_bound and form.is_valid():
            data = form.cleaned_data
            try:
                payments = register_customer_payment(
                    orders[0].customer,
                    data['amount'],
                    data['method'],
                    request.user,
                    orders=orders,
                    paid_on=data['paid_on'],
                    external_transaction_id=data['external_transaction_id'],
                )
            except PaymentError as error:
                self.message_user(request, str(error), messages.ERROR)
                return None
            self.message_user(
                request,
                gettext('Payment registered: %(numbers)s.')
                % {'numbers': ', '.join(payment.number for payment in payments)},
                messages.SUCCESS,
            )
            return None
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': gettext('Register payment'),
            'orders': orders,
            'due': due,
            'form': form,
            'action_checkbox_name': ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, 'admin/orders/order/payment.html', context)

    @admin.action(description=_('Mark selected orders as assembled'), permissions=['ship'])
    def mark_assembled(self, request, queryset):
        self.apply_status(request, queryset, Order.Status.ASSEMBLED)

    @admin.action(description=_('Create waybills for selected orders'), permissions=['ship'])
    def create_waybills(self, request, queryset):
        created = []
        for order in queryset.order_by('ordered_at', 'id'):
            try:
                order = create_waybill(order, request.user)
            except WaybillError as error:
                self.message_user(request, str(error), messages.ERROR)
            else:
                created.append(f'{order.number}: {order.waybill_number}')
        if created:
            self.message_user(
                request, gettext('Waybills created: %(list)s.') % {'list': ', '.join(created)}, messages.SUCCESS
            )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if delivery.provider_creates_waybills():
            return (*fields, 'waybill_number')
        return fields

    @admin.action(description=_('Ship selected orders'), permissions=['ship'])
    def mark_shipped(self, request, queryset):
        self.apply_status(request, queryset, Order.Status.SHIPPED)

    def get_queryset(self, request):
        paid = (
            CustomerPayment.objects.filter(order=OuterRef('pk'))
            .values('order')
            .annotate(total=Sum('amount'))
            .values('total')
        )
        items = (
            OrderItem.objects.filter(order=OuterRef('pk')).values('order').annotate(count=Count('id')).values('count')
        )
        return (
            super()
            .get_queryset(request)
            .annotate(
                paid_total=Coalesce(Subquery(paid, output_field=MONEY), Value(0), output_field=MONEY),
                items_total=Coalesce(Subquery(items), Value(0)),
            )
        )

    def get_urls(self):
        urls = [
            path(
                '<int:pk>/process/<str:step>/',
                self.admin_site.admin_view(self.process_view),
                name='orders_order_process',
            ),
        ]
        return urls + super().get_urls()

    @admin.display(description=_('status'), ordering='status')
    def status_label(self, obj):
        return obj.status_label

    @admin.display(description=_('customer type'), ordering='customer__type')
    def customer_type(self, obj):
        return obj.customer.get_type_display()

    @admin.display(description=_('paid'), ordering='paid_total')
    def paid_amount(self, obj):
        return obj.paid_total

    @admin.display(description=_('items'), ordering='items_total')
    def items_count(self, obj):
        return obj.items_total

    def change_view(self, request, object_id, form_url='', extra_context=None):
        order = self.get_object(request, object_id)
        if order is not None:
            items = list(order.items.select_related('part__stock').order_by('id'))
            extra_context = {
                **(extra_context or {}),
                'order_obj': order,
                'check': confirmation_check(order),
                'refund_due': refund_preview(order),
                'paid_total': order.paid_total,
                'balance': max(order.total - order.paid_total, 0),
                'processing_items': items,
                'can_process': self.has_change_permission(request, order),
                'can_await_payment': order.can_change_to(Order.Status.AWAITING_PAYMENT),
                'can_cancel': order.can_change_to(Order.Status.CANCELLED),
            }
        return super().change_view(request, object_id, form_url, extra_context)

    def process_view(self, request, pk, step):
        order = get_object_or_404(self.get_queryset(request), pk=pk)
        if not self.has_change_permission(request, order):
            raise PermissionDenied
        change_url = reverse('admin:orders_order_change', args=[order.pk])
        if step == 'cancel' and request.method != 'POST':
            return self.render_cancel(request, [order], CancelOrderForm(), single=True)
        if request.method != 'POST':
            return redirect(change_url)
        expected = request.POST.get('expected_status') or None
        targets = {
            'confirm': Order.Status.CONFIRMED,
            'await_payment': Order.Status.AWAITING_PAYMENT,
            'cancel': Order.Status.CANCELLED,
        }
        if step not in targets:
            return redirect(change_url)
        reason = ''
        if step == 'cancel':
            form = CancelOrderForm(request.POST)
            if not form.is_valid():
                return self.render_cancel(request, [order], form, single=True)
            reason = form.cleaned_data['reason']
        try:
            change_order_status(
                order,
                targets[step],
                request.user,
                reason=reason,
                expected_status=expected,
                comment=request.POST.get('comment', ''),
            )
        except StatusChangeError as error:
            self.message_user(request, str(error), messages.ERROR)
        else:
            order.refresh_from_db()
            self.message_user(
                request,
                gettext('Order %(number)s: %(status)s.') % {'number': order.number, 'status': order.status_label},
                messages.SUCCESS,
            )
        return redirect(change_url)

    def render_cancel(self, request, orders, form, single=False):
        rows = [(order, refund_preview(order)) for order in orders]
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': gettext('Cancel orders'),
            'rows': rows,
            'form': form,
            'single': single,
            'action_checkbox_name': ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, 'admin/orders/order/cancel.html', context)

    def apply_status(self, request, queryset, status, reason=''):
        changed = 0
        errors = []
        for order in queryset:
            try:
                change_order_status(order, status, request.user, reason)
            except StatusChangeError as error:
                errors.append(str(error))
                continue
            changed += 1
        if changed:
            self.message_user(
                request,
                gettext('Orders processed: %(count)d.') % {'count': changed},
                messages.SUCCESS,
            )
        if errors:
            self.message_user(
                request,
                gettext('Orders skipped: %(count)d. %(reasons)s') % {'count': len(errors), 'reasons': ' '.join(errors)},
                messages.WARNING,
            )

    @admin.action(description=_('Confirm selected orders'), permissions=['change'])
    def mark_confirmed(self, request, queryset):
        self.apply_status(request, queryset, Order.Status.CONFIRMED)

    @admin.action(description=_('Cancel selected orders'), permissions=['change'])
    def mark_cancelled(self, request, queryset):
        form = CancelOrderForm(request.POST if 'apply' in request.POST else None)
        if form.is_bound and form.is_valid():
            self.apply_status(request, queryset, Order.Status.CANCELLED, form.cleaned_data['reason'])
            return None
        return self.render_cancel(request, list(queryset), form)


@admin.register(CustomerReturn)
class CustomerReturnAdmin(DocumentAdmin):
    list_display = (
        'number',
        'order_number',
        'customer',
        'part',
        'quantity',
        'refund_amount',
        'reason',
        'short_comment',
        'return_date',
        'status',
    )
    list_filter = (ReturnStatusFilter, 'reason', 'is_defective', 'return_date')
    list_select_related = ('order_item__order__customer__user', 'order_item__part', 'reason')
    search_fields = ('order_item__part__sku', 'order_item__part__name', 'order_item__order__customer__user__email')
    ordering = ('-return_date', '-id')
    raw_id_fields = ('order_item',)
    readonly_fields = ('status', 'comment', 'manager_comment', 'reviewed_by', 'reviewed_at', 'created_at', 'updated_at')
    actions = ('mark_approved', 'mark_rejected', 'receive_to_stock', 'receive_defective')
    change_form_before_template = 'admin/orders/customerreturn/review.html'

    def has_receive_permission(self, request):
        return request.user.has_perm('warehouse.change_stock')

    def apply_receipt(self, request, queryset, is_defective):
        received = 0
        for customer_return in queryset:
            try:
                receive_customer_return(customer_return, request.user, is_defective)
            except WarehouseError as error:
                self.message_user(request, str(error), messages.WARNING)
                continue
            received += 1
        if received:
            self.message_user(request, gettext('Returns received: %(count)d.') % {'count': received}, messages.SUCCESS)

    @admin.action(description=_('Receive selected returns to stock'), permissions=['receive'])
    def receive_to_stock(self, request, queryset):
        self.apply_receipt(request, queryset, False)

    @admin.action(description=_('Receive selected returns as defective'), permissions=['receive'])
    def receive_defective(self, request, queryset):
        self.apply_receipt(request, queryset, True)

    @admin.display(description=_('order'), ordering='order_item__order')
    def order_number(self, obj):
        return obj.order_item.order.number

    @admin.display(description=_('customer'), ordering='order_item__order__customer')
    def customer(self, obj):
        return obj.order_item.order.customer

    @admin.display(description=_('part'), ordering='order_item__part__name')
    def part(self, obj):
        return obj.order_item.part

    @admin.display(description=_('customer comment'))
    def short_comment(self, obj):
        return Truncator(obj.comment).chars(40)

    def get_urls(self):
        urls = [
            path(
                '<int:pk>/review/<str:decision>/',
                self.admin_site.admin_view(require_POST(self.review_view)),
                name='orders_customerreturn_review',
            ),
        ]
        return urls + super().get_urls()

    def change_view(self, request, object_id, form_url='', extra_context=None):
        customer_return = self.get_object(request, object_id)
        if customer_return is not None:
            item = customer_return.order_item
            extra_context = {
                **(extra_context or {}),
                'return_obj': customer_return,
                'order_obj': item.order,
                'returned': returned_quantities([item.pk]).get(item.pk, 0),
                'deadline': return_deadline(item.order),
                'can_review': customer_return.status == CustomerReturn.Status.REQUESTED
                and self.has_change_permission(request, customer_return),
                'reject_form': RejectReturnForm(),
            }
        return super().change_view(request, object_id, form_url, extra_context)

    def review_view(self, request, pk, decision):
        customer_return = get_object_or_404(CustomerReturn, pk=pk)
        if not self.has_change_permission(request, customer_return):
            raise PermissionDenied
        try:
            review_return(customer_return, decision == 'approve', request.user, request.POST.get('comment', ''))
        except ReturnReviewError as error:
            self.message_user(request, str(error), messages.ERROR)
        else:
            self.message_user(request, gettext('The return request has been reviewed.'), messages.SUCCESS)
        return redirect('admin:orders_customerreturn_change', customer_return.pk)

    def apply_review(self, request, queryset, approve, comment=''):
        changed = 0
        errors = []
        for customer_return in queryset:
            try:
                review_return(customer_return, approve, request.user, comment)
            except ReturnReviewError as error:
                errors.append(str(error))
                continue
            changed += 1
        if changed:
            self.message_user(
                request, gettext('Return requests reviewed: %(count)d.') % {'count': changed}, messages.SUCCESS
            )
        if errors:
            self.message_user(
                request,
                gettext('Return requests skipped: %(count)d. %(reasons)s')
                % {'count': len(errors), 'reasons': ' '.join(errors)},
                messages.WARNING,
            )

    @admin.action(description=_('Approve selected returns'), permissions=['change'])
    def mark_approved(self, request, queryset):
        self.apply_review(request, queryset, True)

    @admin.action(description=_('Reject selected returns'), permissions=['change'])
    def mark_rejected(self, request, queryset):
        form = RejectReturnForm(request.POST if 'apply' in request.POST else None)
        if form.is_bound and form.is_valid():
            self.apply_review(request, queryset, False, form.cleaned_data['comment'])
            return None
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': gettext('Reject return requests'),
            'returns': queryset,
            'form': form,
            'action_checkbox_name': ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, 'admin/orders/customerreturn/reject.html', context)
