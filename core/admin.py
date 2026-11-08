import re

from django.conf import settings
from django.contrib import admin, messages
from django.http import HttpResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.admin import TabularInline

from core.exports import build_csv, build_pdf, build_xlsx, get_columns, iter_rows

DOCUMENT_NUMBER = re.compile(r'(?:[^\d\s]+-)?0*(\d+)')
XLSX_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def export_filename(modeladmin, extension):
    return f'{modeladmin.model._meta.model_name}_{timezone.localdate():%Y-%m-%d}.{extension}'


def as_attachment(response, filename):
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def export_title(modeladmin):
    return capfirst(str(modeladmin.model._meta.verbose_name_plural))


@admin.action(description=_('Export selected to CSV'), permissions=['view'])
def export_csv(modeladmin, request, queryset):
    names, header = get_columns(modeladmin, request)
    response = StreamingHttpResponse(
        build_csv(header, iter_rows(modeladmin, queryset, names)), content_type='text/csv; charset=utf-8'
    )
    return as_attachment(response, export_filename(modeladmin, 'csv'))


@admin.action(description=_('Export selected to Excel (XLSX)'), permissions=['view'])
def export_xlsx(modeladmin, request, queryset):
    names, header = get_columns(modeladmin, request)
    content = build_xlsx(export_title(modeladmin), header, iter_rows(modeladmin, queryset, names))
    return as_attachment(HttpResponse(content, content_type=XLSX_CONTENT_TYPE), export_filename(modeladmin, 'xlsx'))


@admin.action(description=_('Export selected to PDF'), permissions=['view'])
def export_pdf(modeladmin, request, queryset):
    count = queryset.count()
    if count > settings.PDF_EXPORT_MAX_ROWS:
        modeladmin.message_user(
            request,
            _('PDF export is limited to %(limit)d rows, %(count)d selected. Use XLSX export.')
            % {'limit': settings.PDF_EXPORT_MAX_ROWS, 'count': count},
            messages.ERROR,
        )
        return None
    names, header = get_columns(modeladmin, request)
    content = build_pdf(export_title(modeladmin), header, iter_rows(modeladmin, queryset, names))
    return as_attachment(HttpResponse(content, content_type='application/pdf'), export_filename(modeladmin, 'pdf'))


admin.site.add_action(export_csv)
admin.site.add_action(export_xlsx)
admin.site.add_action(export_pdf)


class ModelAdmin(UnfoldModelAdmin):
    list_per_page = 25
    list_max_show_all = 100
    allow_bulk_delete = True

    def get_actions(self, request, action_location=admin.ActionLocation.CHANGE_LIST):
        actions = super().get_actions(request, action_location)
        if not self.allow_bulk_delete:
            actions.pop('delete_selected', None)
        return actions

    def set_active(self, request, queryset, is_active):
        count = queryset.update(is_active=is_active)
        self.message_user(
            request,
            ngettext('%(count)d record updated.', '%(count)d records updated.', count) % {'count': count},
            messages.SUCCESS,
        )


class ReadOnlyTabularInline(TabularInline):
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class NumberedAdmin(ModelAdmin):
    allow_bulk_delete = False

    @admin.display(description=_('number'), ordering='id')
    def number(self, obj):
        return obj.number

    def get_search_results(self, request, queryset, search_term):
        match = DOCUMENT_NUMBER.fullmatch(search_term.strip())
        if match and hasattr(self.model, 'NUMBER_PREFIX'):
            return queryset.filter(pk=int(match.group(1))), False
        return super().get_search_results(request, queryset, search_term)


class DocumentAdmin(NumberedAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.is_status_final:
            fields += [field.name for field in self.model._meta.fields if field.editable and field.name not in fields]
        return fields

    def change_status(self, request, queryset, status):
        changed = skipped = 0
        for obj in queryset:
            if not obj.can_change_to(status):
                skipped += 1
                continue
            obj.status = status
            obj.save(update_fields=['status', 'updated_at'])
            self.log_status_change(request, obj)
            changed += 1
        self.report_status_change(request, changed, skipped)

    def log_status_change(self, request, obj):
        self.log_change(request, obj, [{'changed': {'fields': ['status']}}])

    def report_status_change(self, request, changed, skipped):
        if changed:
            self.message_user(
                request,
                ngettext('Status changed for %(count)d record.', 'Status changed for %(count)d records.', changed)
                % {'count': changed},
                messages.SUCCESS,
            )
        if skipped:
            self.message_user(
                request,
                ngettext(
                    '%(count)d record skipped: this status change is not allowed.',
                    '%(count)d records skipped: this status change is not allowed.',
                    skipped,
                )
                % {'count': skipped},
                messages.WARNING,
            )
