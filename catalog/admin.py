from django.contrib import admin, messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db.models import F
from django.http import HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline
from unfold.decorators import action

from catalog.forms import PriceImportForm
from catalog.models import Part
from catalog.services.price_import import ImportFileError, errors_to_csv, import_prices
from core.admin import ModelAdmin, ReadOnlyTabularInline
from pricing.models import WholesalePrice
from purchasing.models import SupplierOffer
from purchasing.services import compare_offers
from warehouse.models import Stock

IMPORT_ERRORS_SESSION_KEY = 'price_import_errors'


class WholesalePriceInline(TabularInline):
    model = WholesalePrice
    extra = 0
    autocomplete_fields = ('price_group',)


class SupplierOfferInline(TabularInline):
    model = SupplierOffer
    extra = 0
    autocomplete_fields = ('supplier',)


class StockInline(ReadOnlyTabularInline):
    model = Stock
    fields = ('quantity', 'reserved', 'min_quantity', 'average_cost')
    readonly_fields = fields


@admin.register(Part)
class PartAdmin(ModelAdmin):
    list_display = ('sku', 'name', 'manufacturer', 'retail_price', 'stock_quantity', 'is_active')
    list_display_links = ('sku', 'name')
    list_filter = ('is_active', 'manufacturer')
    search_fields = ('sku', 'sku_normalized', 'name', 'manufacturer')
    ordering = ('name',)
    readonly_fields = ('sku_normalized',)
    inlines = (StockInline, WholesalePriceInline, SupplierOfferInline)
    actions = ('make_active', 'make_inactive')
    actions_list = ('import_price_list',)
    change_form_after_template = 'admin/catalog/part/offers.html'

    def change_view(self, request, object_id, form_url='', extra_context=None):
        part = self.get_object(request, object_id)
        if part is not None:
            extra_context = {**(extra_context or {}), 'offers': compare_offers(part)}
        return super().change_view(request, object_id, form_url, extra_context)

    def get_urls(self):
        urls = [
            path(
                'import/errors.csv',
                self.admin_site.admin_view(self.import_errors_view),
                name='catalog_part_import_errors',
            )
        ]
        return urls + super().get_urls()

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(stock_quantity=F('stock__quantity'))

    @admin.display(description=_('in stock'), ordering='stock_quantity')
    def stock_quantity(self, obj):
        return obj.stock_quantity

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        Stock.objects.get_or_create(part=obj)

    def has_import_permission(self, request):
        return self.has_add_permission(request) and self.has_change_permission(request)

    @admin.action(description=_('Mark selected as active'), permissions=['change'])
    def make_active(self, request, queryset):
        self.set_active(request, queryset, True)

    @admin.action(description=_('Mark selected as inactive'), permissions=['change'])
    def make_inactive(self, request, queryset):
        self.set_active(request, queryset, False)

    @action(description=_('Import price list'), url_path='import', icon='upload_file', permissions=['import'])
    def import_price_list(self, request):
        result = None
        form = PriceImportForm(request.POST or None, request.FILES or None)
        if request.method == 'POST' and form.is_valid():
            dry_run = form.cleaned_data['mode'] == PriceImportForm.MODE_CHECK
            try:
                result = import_prices(form.cleaned_data['file'], dry_run=dry_run)
            except ImportFileError as error:
                form.add_error('file', str(error))
            else:
                request.session[IMPORT_ERRORS_SESSION_KEY] = [vars(error) for error in result.errors]
                if not dry_run and (result.created or result.updated):
                    self.log_import(request, result)
                    messages.success(
                        request,
                        gettext('Price list imported: %(created)d created, %(updated)d updated.')
                        % {'created': result.created, 'updated': result.updated},
                    )
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': gettext('Import price list'),
            'form': form,
            'result': result,
            'changelist_url': reverse('admin:catalog_part_changelist'),
        }
        return TemplateResponse(request, 'admin/catalog/part/import.html', context)

    def import_errors_view(self, request):
        if not self.has_import_permission(request):
            raise PermissionDenied
        errors = request.session.get(IMPORT_ERRORS_SESSION_KEY)
        if not errors:
            return redirect('admin:catalog_part_import_price_list')
        filename = f'price_import_errors_{timezone.localdate():%Y-%m-%d}.csv'
        response = HttpResponse(errors_to_csv(errors), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response

    def log_import(self, request, result):
        LogEntry.objects.create(
            user=request.user,
            content_type=ContentType.objects.get_for_model(Part),
            object_repr=gettext('Price list import'),
            action_flag=CHANGE,
            change_message=gettext('Price list import: %(created)d created, %(updated)d updated.')
            % {'created': result.created, 'updated': result.updated},
        )
