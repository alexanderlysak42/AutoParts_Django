from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.forms.models import BaseInlineFormSet
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline

from core.admin import DocumentAdmin, ModelAdmin, ReadOnlyTabularInline
from core.forms import PhoneNormalizeMixin
from finance.models import SupplierPayment
from finance.services import get_payable, get_purchase_balance
from warehouse.services import WarehouseError, receive_purchase, ship_supplier_return

from .models import Purchase, PurchaseItem, Supplier, SupplierOffer, SupplierReturn
from .services import offer_price


def can_move_stock(request):
    return request.user.has_perm('warehouse.change_stock')


class SupplierOfferInline(TabularInline):
    model = SupplierOffer
    extra = 0
    autocomplete_fields = ('part',)


class SupplierForm(PhoneNormalizeMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ('name', 'address', 'phone', 'edrpou', 'is_active')


@admin.register(Supplier)
class SupplierAdmin(ModelAdmin):
    form = SupplierForm
    list_display = ('name', 'edrpou', 'phone', 'offers_count', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'edrpou')
    ordering = ('name',)
    inlines = (SupplierOfferInline,)
    actions = ('make_active', 'make_inactive')
    change_form_before_template = 'admin/purchasing/supplier/payable.html'

    def change_view(self, request, object_id, form_url='', extra_context=None):
        supplier = self.get_object(request, object_id)
        if supplier is not None:
            balance = get_payable(supplier)
            extra_context = {**(extra_context or {}), 'payable': max(balance, 0), 'prepaid': max(-balance, 0)}
        return super().change_view(request, object_id, form_url, extra_context)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(offers_count=Count('offers', distinct=True))

    @admin.display(description=_('offers'), ordering='offers_count')
    def offers_count(self, obj):
        return obj.offers_count

    @admin.action(description=_('Mark selected as active'), permissions=['change'])
    def make_active(self, request, queryset):
        self.set_active(request, queryset, True)

    @admin.action(description=_('Mark selected as inactive'), permissions=['change'])
    def make_inactive(self, request, queryset):
        self.set_active(request, queryset, False)


@admin.register(SupplierOffer)
class SupplierOfferAdmin(ModelAdmin):
    list_display = ('part', 'supplier', 'purchase_price')
    list_filter = ('supplier',)
    list_select_related = ('part', 'supplier')
    search_fields = ('part__sku', 'part__sku_normalized', 'part__name', 'supplier__name')
    autocomplete_fields = ('supplier', 'part')


class PurchaseItemForm(forms.ModelForm):
    class Meta:
        model = PurchaseItem
        fields = ('part', 'quantity_ordered', 'purchase_price')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'purchase_price' in self.fields:
            self.fields['purchase_price'].required = False
            self.fields['purchase_price'].help_text = _('Leave empty to take the price from the supplier offer.')


class PurchaseItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        supplier = getattr(self.instance, 'supplier', None)
        for form in self.forms:
            if not hasattr(form, 'cleaned_data') or form.cleaned_data.get('DELETE'):
                continue
            part = form.cleaned_data.get('part')
            if part is None or form.cleaned_data.get('purchase_price') is not None:
                continue
            price = offer_price(supplier, part) if supplier else None
            if price is None:
                form.add_error('purchase_price', _('The supplier has no offer for this part. Enter the price.'))
            else:
                form.cleaned_data['purchase_price'] = price
                form.instance.purchase_price = price


class PurchaseItemInline(TabularInline):
    model = PurchaseItem
    form = PurchaseItemForm
    formset = PurchaseItemFormSet
    extra = 0
    autocomplete_fields = ('part',)
    fields = ('part', 'quantity_ordered', 'quantity_received', 'shortfall', 'purchase_price', 'line_total')
    readonly_fields = ('quantity_received', 'shortfall', 'line_total')

    def is_editable(self, obj):
        return obj is None or obj.status == Purchase.Status.DRAFT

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

    @admin.display(description=_('shortfall'))
    def shortfall(self, obj):
        if obj.pk is None or obj.purchase.status != Purchase.Status.RECEIVED:
            return ''
        return obj.quantity_ordered - obj.quantity_received or ''


class SupplierPaymentInline(ReadOnlyTabularInline):
    model = SupplierPayment
    fields = ('number', 'paid_on', 'amount')
    readonly_fields = fields


@admin.register(Purchase)
class PurchaseAdmin(DocumentAdmin):
    list_display = ('number', 'purchase_date', 'supplier', 'status', 'total', 'paid_amount', 'created_by')
    list_filter = ('status', 'supplier', 'purchase_date')
    list_select_related = ('supplier', 'created_by')
    date_hierarchy = 'purchase_date'
    search_fields = ('supplier__name',)
    autocomplete_fields = ('supplier',)
    readonly_fields = ('status', 'total', 'created_by', 'created_at', 'updated_at')
    inlines = (PurchaseItemInline, SupplierPaymentInline)
    actions = ('mark_placed', 'mark_cancelled')
    change_form_before_template = 'admin/purchasing/purchase/receive_link.html'

    def get_queryset(self, request):
        paid = (
            SupplierPayment.objects.filter(purchase=OuterRef('pk'))
            .values('purchase')
            .annotate(total=Sum('amount'))
            .values('total')
        )
        money = DecimalField(max_digits=12, decimal_places=2)
        return (
            super()
            .get_queryset(request)
            .annotate(paid_total=Coalesce(Subquery(paid, output_field=money), Value(0), output_field=money))
        )

    @admin.display(description=_('paid'), ordering='paid_total')
    def paid_amount(self, obj):
        return obj.paid_total

    def get_urls(self):
        urls = [
            path(
                '<int:pk>/receive/',
                self.admin_site.admin_view(self.receive_view),
                name='purchasing_purchase_receive',
            ),
        ]
        return urls + super().get_urls()

    def change_view(self, request, object_id, form_url='', extra_context=None):
        purchase = self.get_object(request, object_id)
        if purchase is not None:
            extra_context = {
                **(extra_context or {}),
                'can_receive': can_move_stock(request)
                and purchase.status in (Purchase.Status.PLACED, Purchase.Status.PARTIALLY_RECEIVED),
                'purchase_obj': purchase,
                'purchase_balance': get_purchase_balance(purchase),
            }
        return super().change_view(request, object_id, form_url, extra_context)

    def receive_view(self, request, pk):
        purchase = get_object_or_404(Purchase, pk=pk)
        if not can_move_stock(request):
            raise PermissionDenied
        items = list(purchase.items.select_related('part').order_by('id'))
        error = ''
        if request.method == 'POST':
            try:
                quantities = {item.pk: int(request.POST.get(f'received_{item.pk}') or 0) for item in items}
                receive_purchase(purchase, quantities, request.user, close='close' in request.POST)
            except ValueError:
                error = gettext('Enter whole numbers.')
            except WarehouseError as exception:
                error = str(exception)
            else:
                self.message_user(request, gettext('The goods have been received.'), messages.SUCCESS)
                return redirect('admin:purchasing_purchase_change', purchase.pk)
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': gettext('Receive purchase %(number)s') % {'number': purchase.number},
            'purchase': purchase,
            'items': [(item, item.quantity_ordered - item.quantity_received) for item in items],
            'error': error,
            'change_url': reverse('admin:purchasing_purchase_change', args=[purchase.pk]),
        }
        return TemplateResponse(request, 'admin/purchasing/purchase/receive.html', context)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recalculate_total()

    @admin.action(description=_('Place selected purchases'), permissions=['change'])
    def mark_placed(self, request, queryset):
        self.change_status(request, queryset, Purchase.Status.PLACED)

    @admin.action(description=_('Cancel selected purchases'), permissions=['change'])
    def mark_cancelled(self, request, queryset):
        self.change_status(request, queryset, Purchase.Status.CANCELLED)


@admin.register(SupplierReturn)
class SupplierReturnAdmin(DocumentAdmin):
    list_display = (
        'number',
        'purchase_number',
        'part',
        'return_date',
        'reason',
        'quantity',
        'amount',
        'status',
    )
    list_filter = ('status', 'reason', 'return_date')
    list_select_related = ('purchase_item__purchase', 'purchase_item__part', 'reason')
    search_fields = ('purchase_item__part__sku', 'purchase_item__part__name', 'purchase_item__purchase__supplier__name')
    ordering = ('-return_date', '-id')
    raw_id_fields = ('purchase_item',)
    readonly_fields = ('status', 'created_at', 'updated_at')
    actions = ('ship_to_supplier',)

    def has_move_permission(self, request):
        return can_move_stock(request)

    @admin.action(description=_('Ship selected returns to the supplier'), permissions=['move'])
    def ship_to_supplier(self, request, queryset):
        shipped = 0
        errors = []
        for supplier_return in queryset:
            try:
                ship_supplier_return(supplier_return, request.user)
            except WarehouseError as error:
                errors.append(str(error))
                continue
            shipped += 1
        if shipped:
            self.message_user(request, gettext('Returns shipped: %(count)d.') % {'count': shipped}, messages.SUCCESS)
        for error in errors:
            self.message_user(request, error, messages.WARNING)

    @admin.display(description=_('purchase'), ordering='purchase_item__purchase')
    def purchase_number(self, obj):
        return obj.purchase_item.purchase.number

    @admin.display(description=_('part'), ordering='purchase_item__part__name')
    def part(self, obj):
        return obj.purchase_item.part
