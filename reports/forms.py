from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


class ReportForm(forms.Form):
    report_type = forms.ChoiceField(label=_('Report'))
    start = forms.DateField(label=_('From'), widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(label=_('To'), widget=forms.DateInput(attrs={'type': 'date'}))

    def __init__(self, *args, report_choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['report_type'].choices = report_choices

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get('start'), cleaned.get('end')
        if start and end and start > end:
            raise ValidationError(_('The start date must not be later than the end date.'))
        return cleaned
