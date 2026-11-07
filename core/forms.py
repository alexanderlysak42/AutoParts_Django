from django import forms

from core.validators import normalize_phone


class BootstrapFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            css = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            field.widget.attrs['class'] = css

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                self.fields[name].widget.attrs['class'] += ' is-invalid'


class PhoneNormalizeMixin:
    phone_fields = ('phone',)

    def _post_clean(self):
        for name in self.phone_fields:
            if name in self.cleaned_data and self.cleaned_data[name]:
                self.cleaned_data[name] = normalize_phone(self.cleaned_data[name])
        super()._post_clean()
