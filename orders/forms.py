import re

from django import forms
from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _

from core.choices import DeliveryMethod, PaymentMethod

from .services import can_use_deferred_payment

phone_validator = RegexValidator(r'^\+380\d{9}$', _('Enter the phone number in the format +380XXXXXXXXX.'))


def normalize_phone(value):
    digits = re.sub(r'[\s\-()]', '', value or '')
    if re.fullmatch(r'0\d{9}', digits):
        return f'+38{digits}'
    if re.fullmatch(r'380\d{9}', digits):
        return f'+{digits}'
    return digits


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
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+380XXXXXXXXX', 'inputmode': 'tel'}),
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
