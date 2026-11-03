from django.db.models import F
from django.http import HttpResponsePermanentRedirect
from django.urls import reverse
from django.views.generic import DetailView, ListView

from catalog.forms import SORT_ORDERING, CatalogFilterForm
from catalog.models import Part
from catalog.services.search import search_parts
from customers.selectors import get_request_customer
from pricing.services import annotate_sale_price, get_price_group


class CustomerPriceMixin:
    def get_customer(self):
        if not hasattr(self, '_customer'):
            self._customer = get_request_customer(self.request)
        return self._customer

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['price_group'] = get_price_group(self.get_customer())
        return context


class PartListView(CustomerPriceMixin, ListView):
    template_name = 'catalog/part_list.html'
    context_object_name = 'parts'
    paginate_by = 24

    def get_queryset(self):
        self.form = CatalogFilterForm(self.request.GET)
        self.form.is_valid()
        data = self.form.cleaned_data
        query = data.get('q', '')
        queryset = search_parts(Part.objects.filter(is_active=True).select_related('stock'), query)
        if data.get('manufacturer'):
            queryset = queryset.filter(manufacturer__in=data['manufacturer'])
        if data.get('in_stock'):
            queryset = queryset.filter(stock__quantity__gt=F('stock__reserved'))
        queryset = annotate_sale_price(queryset, self.get_customer())
        sort = data.get('sort') or ('' if query else 'name')
        if sort:
            queryset = queryset.order_by(*SORT_ORDERING[sort])
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['form'] = self.form
        return context


class PartDetailView(CustomerPriceMixin, DetailView):
    template_name = 'catalog/part_detail.html'
    context_object_name = 'part'

    def get_queryset(self):
        queryset = Part.objects.filter(is_active=True).select_related('stock')
        return annotate_sale_price(queryset, self.get_customer())

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if kwargs.get('slug', '') != self.object.slug:
            url = self.object.get_absolute_url()
            if request.GET:
                url = f'{url}?{request.GET.urlencode()}'
            return HttpResponsePermanentRedirect(url)
        return self.render_to_response(self.get_context_data(object=self.object))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        back_url = reverse('catalog:list')
        if self.request.GET:
            back_url = f'{back_url}?{self.request.GET.urlencode()}'
        context['back_url'] = back_url
        return context
