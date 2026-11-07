from django import forms
from django.utils.translation import gettext_lazy as _

from core.choices import DeliveryMethod, PaymentMethod, ReturnReason
from core.validators import PHONE_HELP_TEXT, PHONE_PLACEHOLDER, normalize_phone, phone_validator

from .services import can_use_deferred_payment


class CheckoutForm(forms.Form):
    delivery_method = forms.ChoiceField(
        label=_('Delivery method'),
        choices=DeliveryMethod.choices,
        initial=DeliveryMethod.PICKUP,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    delivery_address = forms.CharField(
        label=_('Delivery address'),
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
    )
    contact_phone = forms.CharField(
        label=_('Phone'),
        max_length=20,
        help_text=PHONE_HELP_TEXT,
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': PHONE_PLACEHOLDER, 'inputmode': 'tel', 'type': 'tel'}
        ),
    )
    payment_method = forms.ChoiceField(
        label=_('Payment method'),
        choices=PaymentMethod.choices,
        initial=PaymentMethod.ON_DELIVERY,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    comment = forms.CharField(
        label=_('Comment'),
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
    )

    def __init__(self, *args, customer, **kwargs):
        super().__init__(*args, **kwargs)
        if not can_use_deferred_payment(customer):
            self.fields['payment_method'].choices = [
                choice for choice in PaymentMethod.choices if choice[0] != PaymentMethod.DEFERRED
            ]
        if not self.is_bound:
            self.initial.setdefault('contact_phone', normalize_phone(customer.phone))
            self.initial.setdefault('delivery_address', customer.delivery_address)

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields and 'form-control' in self.fields[name].widget.attrs.get('class', ''):
                self.fields[name].widget.attrs['class'] += ' is-invalid'

    def clean_contact_phone(self):
        phone = normalize_phone(self.cleaned_data['contact_phone'])
        phone_validator(phone)
        return phone

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get('delivery_method') == DeliveryMethod.COURIER
            and not cleaned_data.get('delivery_address', '').strip()
        ):
            self.add_error('delivery_address', _('Enter a delivery address.'))
        return cleaned_data


class CancelOrderForm(forms.Form):
    reason = forms.CharField(label=_('Cancellation reason'), max_length=500, widget=forms.Textarea(attrs={'rows': 3}))


class ReturnRequestForm(forms.Form):
    comment = forms.CharField(
        label=_('Comment'),
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
    )

    def __init__(self, *args, items, **kwargs):
        super().__init__(*args, **kwargs)
        self.items = items
        for item in items:
            self.fields[f'quantity_{item.pk}'] = forms.IntegerField(
                label=_('Quantity'),
                min_value=0,
                max_value=item.returnable,
                initial=0,
                error_messages={'max_value': _('You can return at most %(limit_value)s pcs.')},
                widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': item.returnable}),
            )
            self.fields[f'reason_{item.pk}'] = forms.ChoiceField(
                label=_('Reason'),
                required=False,
                choices=[('', '-'), *ReturnReason.choices],
                widget=forms.Select(attrs={'class': 'form-select'}),
            )

    def rows(self):
        return [(item, self[f'quantity_{item.pk}'], self[f'reason_{item.pk}']) for item in self.items]

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                css = self.fields[name].widget.attrs.get('class', '')
                self.fields[name].widget.attrs['class'] = f'{css} is-invalid'

    def clean(self):
        cleaned_data = super().clean()
        selected = False
        for item in self.items:
            quantity = cleaned_data.get(f'quantity_{item.pk}')
            if quantity:
                selected = True
                if not cleaned_data.get(f'reason_{item.pk}'):
                    self.add_error(f'reason_{item.pk}', _('Select a return reason.'))
        if not self.errors and not selected:
            raise forms.ValidationError(_('Select at least one part to return.'))
        return cleaned_data

    def lines(self):
        return {
            item.pk: (self.cleaned_data[f'quantity_{item.pk}'] or 0, self.cleaned_data[f'reason_{item.pk}'])
            for item in self.items
        }
