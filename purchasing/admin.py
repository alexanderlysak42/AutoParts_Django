from django import forms
from django.contrib import admin
from django.db.models import Count
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline

from core.admin import DocumentAdmin, ModelAdmin, ReadOnlyTabularInline
from core.forms import PhoneNormalizeMixin
from finance.models import SupplierPayment

from .models import Purchase, PurchaseItem, Supplier, SupplierOffer, SupplierReturn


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


class PurchaseItemInline(TabularInline):
    model = PurchaseItem
    extra = 0
    autocomplete_fields = ('part',)
    fields = ('part', 'quantity_ordered', 'quantity_received', 'purchase_price', 'line_total')
    readonly_fields = ('quantity_received', 'line_total')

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


class SupplierPaymentInline(ReadOnlyTabularInline):
    model = SupplierPayment
    fields = ('number', 'paid_on', 'amount')
    readonly_fields = fields


@admin.register(Purchase)
class PurchaseAdmin(DocumentAdmin):
    list_display = ('number', 'purchase_date', 'supplier', 'status', 'total', 'created_by')
    list_filter = ('status', 'supplier', 'purchase_date')
    list_select_related = ('supplier', 'created_by')
    date_hierarchy = 'purchase_date'
    search_fields = ('supplier__name',)
    autocomplete_fields = ('supplier',)
    readonly_fields = ('status', 'total', 'created_by', 'created_at', 'updated_at')
    inlines = (PurchaseItemInline, SupplierPaymentInline)
    actions = ('mark_placed', 'mark_cancelled')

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

    @admin.display(description=_('purchase'), ordering='purchase_item__purchase')
    def purchase_number(self, obj):
        return obj.purchase_item.purchase.number

    @admin.display(description=_('part'), ordering='purchase_item__part__name')
    def part(self, obj):
        return obj.purchase_item.part
