from django.contrib import admin, messages
from django.db.models import F
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _

from core.admin import ModelAdmin
from purchasing.services import create_shortage_purchases

from .models import LowStockNotification, Stock, StockMovement


class BelowMinimumFilter(admin.SimpleListFilter):
    title = _('Below minimum')
    parameter_name = 'below_minimum'

    def lookups(self, request, model_admin):
        return (('yes', _('Yes')), ('no', _('No')))

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(quantity__lt=F('min_quantity'))
        if self.value() == 'no':
            return queryset.filter(quantity__gte=F('min_quantity'))
        return queryset


@admin.register(Stock)
class StockAdmin(ModelAdmin):
    list_display = ('part', 'quantity', 'reserved', 'available', 'min_quantity', 'average_cost', 'is_below_minimum')
    list_filter = (BelowMinimumFilter,)
    list_select_related = ('part',)
    search_fields = ('part__sku', 'part__sku_normalized', 'part__name')
    ordering = ('part__name',)
    fields = ('part', 'quantity', 'reserved', 'available', 'min_quantity', 'average_cost')
    readonly_fields = ('part', 'quantity', 'reserved', 'available', 'average_cost')
    actions = ('create_purchase',)

    def has_add_permission(self, request):
        return False

    def has_purchase_permission(self, request):
        return request.user.has_perm('purchasing.add_purchase')

    @admin.action(description=_('Create purchase for parts below minimum'), permissions=['purchase'])
    def create_purchase(self, request, queryset):
        purchases, skipped = create_shortage_purchases(queryset.select_related('part'), request.user)
        if purchases:
            self.message_user(
                request,
                gettext('Draft purchases created: %(numbers)s.')
                % {'numbers': ', '.join(purchase.number for purchase in purchases)},
                messages.SUCCESS,
            )
        else:
            self.message_user(request, gettext('No selected parts are below the minimum.'), messages.WARNING)
        if skipped:
            self.message_user(
                request,
                gettext('No supplier offers: %(parts)s.') % {'parts': ', '.join(str(part) for part in skipped)},
                messages.WARNING,
            )

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description=_('available'))
    def available(self, obj):
        return obj.available

    @admin.display(boolean=True, description=_('Below minimum'))
    def is_below_minimum(self, obj):
        return obj.is_below_minimum


@admin.register(StockMovement)
class StockMovementAdmin(ModelAdmin):
    list_display = ('moved_at', 'part', 'movement_type', 'quantity', 'document', 'performed_by')
    list_filter = ('movement_type', 'moved_at')
    list_select_related = (
        'part',
        'performed_by',
        'purchase_item__purchase',
        'order_item__order',
        'customer_return',
        'supplier_return',
    )
    date_hierarchy = 'moved_at'
    search_fields = ('part__sku', 'part__sku_normalized', 'part__name')

    @admin.display(description=_('document'))
    def document(self, obj):
        if obj.purchase_item_id:
            return obj.purchase_item.purchase.number
        if obj.order_item_id:
            return obj.order_item.order.number
        if obj.customer_return_id:
            return obj.customer_return.number
        if obj.supplier_return_id:
            return obj.supplier_return.number
        return ''

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LowStockNotification)
class LowStockNotificationAdmin(ModelAdmin):
    list_display = ('created_at', 'part', 'quantity', 'min_quantity', 'current_quantity', 'is_read')
    list_filter = ('is_read', 'created_at')
    list_select_related = ('part__stock',)
    search_fields = ('part__sku', 'part__name')
    readonly_fields = ('part', 'quantity', 'min_quantity', 'created_at')
    actions = ('mark_read',)

    def has_add_permission(self, request):
        return False

    @admin.display(description=_('in stock now'))
    def current_quantity(self, obj):
        return obj.part.stock.quantity

    @admin.action(description=_('Mark selected as read'), permissions=['change'])
    def mark_read(self, request, queryset):
        count = queryset.update(is_read=True)
        self.message_user(
            request,
            ngettext('%(count)d notification marked as read.', '%(count)d notifications marked as read.', count)
            % {'count': count},
            messages.SUCCESS,
        )
