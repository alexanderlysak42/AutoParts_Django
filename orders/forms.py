from decimal import Decimal

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.choices import DeliveryKind, PaymentKind
from core.validators import PHONE_HELP_TEXT, PHONE_PLACEHOLDER, normalize_phone, phone_validator
from finance.models import CustomerPayment
from integrations.delivery import provider_requires_city
from references.models import DeliveryMethod, PaymentMethod, ReturnReason

from .services import can_use_deferred_payment


class ReferenceRadioField(forms.ModelChoiceField):
    def __init__(self, model, **kwargs):
        super().__init__(
            queryset=model.objects.none(),
            to_field_name='code',
            empty_label=None,
            widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
            **kwargs,
        )


class CheckoutForm(forms.Form):
    delivery_method = ReferenceRadioField(DeliveryMethod, label=_('Delivery method'))
    delivery_city = forms.CharField(
        label=_('City'),
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={'class': 'form-control', 'list': 'delivery-cities', 'autocomplete': 'off'}),
    )
    delivery_city_ref = forms.CharField(required=False, max_length=36, widget=forms.HiddenInput)
    delivery_warehouse = forms.CharField(
        label=_('Branch'),
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={'class': 'form-control', 'list': 'delivery-warehouses', 'autocomplete': 'off'}),
    )
    delivery_warehouse_ref = forms.CharField(required=False, max_length=36, widget=forms.HiddenInput)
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
    payment_method = ReferenceRadioField(PaymentMethod, label=_('Payment method'))
    comment = forms.CharField(
        label=_('Comment'),
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
    )

    def __init__(self, *args, customer, **kwargs):
        super().__init__(*args, **kwargs)
        delivery_methods = DeliveryMethod.objects.filter(is_active=True)
        payment_methods = PaymentMethod.objects.filter(is_active=True)
        if not can_use_deferred_payment(customer):
            payment_methods = payment_methods.exclude(kind=PaymentKind.DEFERRED)
        self.fields['delivery_method'].queryset = delivery_methods
        self.fields['payment_method'].queryset = payment_methods
        if provider_requires_city():
            del self.fields['delivery_address']
        else:
            for name in ('delivery_city', 'delivery_city_ref', 'delivery_warehouse', 'delivery_warehouse_ref'):
                del self.fields[name]
        if not self.is_bound:
            self.initial.setdefault('delivery_method', delivery_methods.filter(kind=DeliveryKind.PICKUP).first())
            self.initial.setdefault('payment_method', payment_methods.filter(kind=PaymentKind.ON_DELIVERY).first())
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
        delivery_method = cleaned_data.get('delivery_method')
        if delivery_method is not None and delivery_method.kind == DeliveryKind.COURIER:
            if 'delivery_address' in self.fields and not cleaned_data.get('delivery_address', '').strip():
                self.add_error('delivery_address', _('Enter a delivery address.'))
            if 'delivery_city' in self.fields:
                if not cleaned_data.get('delivery_city_ref'):
                    self.add_error('delivery_city', _('Select a city from the list.'))
                elif not cleaned_data.get('delivery_warehouse_ref'):
                    self.add_error('delivery_warehouse', _('Select a branch from the list.'))
        return cleaned_data


class CancelOrderForm(forms.Form):
    reason = forms.CharField(label=_('Cancellation reason'), max_length=500, widget=forms.Textarea(attrs={'rows': 3}))


class RegisterPaymentForm(forms.Form):
    amount = forms.DecimalField(label=_('Amount'), max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    method = forms.ChoiceField(label=_('Payment method'), choices=CustomerPayment.Method.choices)
    paid_on = forms.DateField(label=_('Payment date'), initial=timezone.localdate)
    external_transaction_id = forms.CharField(label=_('External transaction ID'), max_length=100, required=False)


class RejectReturnForm(forms.Form):
    comment = forms.CharField(label=_('Rejection reason'), max_length=1000, widget=forms.Textarea(attrs={'rows': 3}))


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
            self.fields[f'reason_{item.pk}'] = forms.ModelChoiceField(
                label=_('Reason'),
                required=False,
                queryset=ReturnReason.objects.filter(is_active=True),
                to_field_name='code',
                empty_label='-',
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
