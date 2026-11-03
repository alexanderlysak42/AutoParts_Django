from django import forms
from django.utils.translation import gettext_lazy as _
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldAdminRadioSelectWidget

from catalog.models import Part

SORT_ORDERING = {
    'name': ('name', 'pk'),
    'price': ('sale_price', 'name', 'pk'),
    '-price': ('-sale_price', 'name', 'pk'),
}


class CatalogFilterForm(forms.Form):
    q = forms.CharField(
        label=_('Search'),
        required=False,
        max_length=100,
        widget=forms.SearchInput(attrs={'class': 'form-control', 'placeholder': _('SKU or part name')}),
    )
    manufacturer = forms.MultipleChoiceField(
        label=_('Manufacturer'),
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
    )
    in_stock = forms.BooleanField(
        label=_('In stock only'),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    sort = forms.ChoiceField(
        label=_('Sort by'),
        required=False,
        choices=[
            ('', _('Best match')),
            ('name', _('Name')),
            ('price', _('Price: low to high')),
            ('-price', _('Price: high to low')),
        ],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        manufacturers = (
            Part.objects.filter(is_active=True)
            .order_by('manufacturer')
            .values_list('manufacturer', flat=True)
            .distinct()
        )
        self.fields['manufacturer'].choices = [(name, name) for name in manufacturers]


class PriceImportForm(forms.Form):
    MODE_CHECK = 'check'
    MODE_LOAD = 'load'

    file = forms.FileField(
        label=_('Price list file'),
        help_text=_('CSV (UTF-8) or XLSX. Columns: sku, name, manufacturer, retail_price; optional: note, is_active.'),
        widget=UnfoldAdminFileFieldWidget(attrs={'accept': '.csv,.xlsx'}),
    )
    mode = forms.ChoiceField(
        label=_('Mode'),
        choices=[(MODE_CHECK, _('Check only, do not change data')), (MODE_LOAD, _('Load valid rows'))],
        initial=MODE_CHECK,
        widget=UnfoldAdminRadioSelectWidget,
    )
