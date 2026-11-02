from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from core.forms import BootstrapFormMixin
from customers.models import Customer


class RegistrationForm(BootstrapFormMixin, forms.Form):
    person_required_fields = ('first_name', 'last_name')
    company_required_fields = ('company_name', 'edrpou', 'contact_person')

    customer_type = forms.ChoiceField(label=_('Client type'), choices=Customer.Type)
    email = forms.EmailField(label=_('E-mail'))
    first_name = forms.CharField(label=_('First name'), max_length=150, required=False)
    last_name = forms.CharField(label=_('Last name'), max_length=150, required=False)
    company_name = forms.CharField(label=_('Company name'), max_length=255, required=False)
    edrpou = forms.RegexField(
        label=_('EDRPOU'),
        regex=r'^\d{8}$',
        required=False,
        error_messages={'invalid': _('The EDRPOU code must contain 8 digits.')},
    )
    contact_person = forms.CharField(label=_('Contact person'), max_length=255, required=False)
    password1 = forms.CharField(label=_('Password'), widget=forms.PasswordInput)
    password2 = forms.CharField(label=_('Password confirmation'), widget=forms.PasswordInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].widget.attrs['autocomplete'] = 'email'
        self.fields['password1'].widget.attrs['autocomplete'] = 'new-password'
        self.fields['password2'].widget.attrs['autocomplete'] = 'new-password'

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise ValidationError(_('A user with this e-mail already exists.'))
        return email

    def clean_edrpou(self):
        edrpou = self.cleaned_data['edrpou']
        if edrpou and Customer.objects.filter(edrpou=edrpou).exists():
            raise ValidationError(_('A company with this EDRPOU is already registered.'))
        return edrpou

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get('password1')
        password2 = cleaned.get('password2')

        if password1 and password2 and password1 != password2:
            self.add_error('password2', _('Passwords do not match.'))
        elif password1:
            user = get_user_model()(
                email=cleaned.get('email', ''),
                first_name=cleaned.get('first_name', ''),
                last_name=cleaned.get('last_name', ''),
            )
            try:
                validate_password(password1, user)
            except ValidationError as error:
                self.add_error('password1', error)

        if cleaned.get('customer_type') == Customer.Type.COMPANY:
            required_fields = self.company_required_fields
        else:
            required_fields = self.person_required_fields
        for name in required_fields:
            if not cleaned.get(name) and name not in self.errors:
                self.add_error(name, _('This field is required.'))

        return cleaned

    def get_service_data(self):
        data = self.cleaned_data
        common = {'email': data['email'], 'password': data['password1'], 'customer_type': data['customer_type']}
        if data['customer_type'] == Customer.Type.COMPANY:
            return {
                **common,
                'company_name': data['company_name'],
                'edrpou': data['edrpou'],
                'contact_person': data['contact_person'],
            }
        return {**common, 'first_name': data['first_name'], 'last_name': data['last_name']}
