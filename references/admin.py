from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from core.admin import ModelAdmin

from .models import DeliveryMethod, OrderStatus, PaymentMethod, ReturnReason

NAME_FIELDS = ('name_uk', 'name_en', 'name_ru')


class ReferenceAdmin(ModelAdmin):
    allow_bulk_delete = False
    list_display = ('code', 'label', 'sort_order', 'is_active')
    list_editable = ('sort_order', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('code', *NAME_FIELDS)
    ordering = ('sort_order', 'code')
    actions = ('make_active', 'make_inactive')

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields.append('code')
        return fields

    @admin.display(description=_('name'))
    def label(self, obj):
        return obj.label

    @admin.action(description=_('Mark selected as active'), permissions=['change'])
    def make_active(self, request, queryset):
        self.set_active(request, queryset, True)

    @admin.action(description=_('Mark selected as inactive'), permissions=['change'])
    def make_inactive(self, request, queryset):
        self.set_active(request, queryset, False)


class KindReferenceAdmin(ReferenceAdmin):
    list_display = ('code', 'label', 'kind', 'sort_order', 'is_active')
    list_filter = ('kind', 'is_active')

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj is not None and obj.orders.exists():
            fields.append('kind')
        return fields


@admin.register(PaymentMethod)
class PaymentMethodAdmin(KindReferenceAdmin):
    pass


@admin.register(DeliveryMethod)
class DeliveryMethodAdmin(KindReferenceAdmin):
    pass


@admin.register(ReturnReason)
class ReturnReasonAdmin(ReferenceAdmin):
    pass


@admin.register(OrderStatus)
class OrderStatusAdmin(ModelAdmin):
    list_display = ('code', 'label', 'badge', 'sort_order')
    list_editable = ('badge', 'sort_order')
    readonly_fields = ('code',)
    ordering = ('sort_order',)

    @admin.display(description=_('name'))
    def label(self, obj):
        return obj.label

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
