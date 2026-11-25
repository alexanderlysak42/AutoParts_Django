from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, StreamingHttpResponse
from django.template.response import TemplateResponse
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _

from core.admin import XLSX_CONTENT_TYPE, ModelAdmin, as_attachment
from core.exports import build_csv, build_pdf, build_xlsx

from .forms import ReportForm
from .models import FinancialReport
from .services import REPORT_TYPES, allowed_report_types, build_report, can_see_costs

EXPORT_FORMATS = ('csv', 'xlsx', 'pdf')


@admin.register(FinancialReport)
class FinancialReportAdmin(ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        allowed = allowed_report_types(request.user)
        if not allowed or not self.has_view_permission(request):
            raise PermissionDenied
        today = timezone.localdate()
        report_choices = [(key, str(REPORT_TYPES[key][0])) for key in allowed]
        form = ReportForm(
            request.GET or None,
            initial={'report_type': allowed[0], 'start': today.replace(day=1), 'end': today},
            report_choices=report_choices,
        )
        report = None
        if form.is_valid():
            data = form.cleaned_data
            report = build_report(
                data['report_type'], data['start'], data['end'], with_costs=can_see_costs(request.user)
            )
            export = request.GET.get('export')
            if export in EXPORT_FORMATS:
                return self.export(report, data, export)
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': _('Financial reports'),
            'form': form,
            'report': report,
            'export_query': request.GET.urlencode(),
        }
        return TemplateResponse(request, 'admin/reports/financialreport/report.html', context | (extra_context or {}))

    def export(self, report, data, export_format):
        period = f'{data["start"]:%Y-%m-%d}_{data["end"]:%Y-%m-%d}'
        filename = f'{data["report_type"]}_{period}.{export_format}'
        title = capfirst(report.title)
        header = [str(column) for column in report.columns]
        rows = report.rows + ([report.totals] if report.totals else [])
        if export_format == 'csv':
            response = StreamingHttpResponse(build_csv(header, rows), content_type='text/csv; charset=utf-8')
        elif export_format == 'xlsx':
            response = HttpResponse(build_xlsx(title, header, rows), content_type=XLSX_CONTENT_TYPE)
        else:
            response = HttpResponse(build_pdf(title, header, rows), content_type='application/pdf')
        return as_attachment(response, filename)
