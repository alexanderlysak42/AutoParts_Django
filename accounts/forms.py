from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.utils.translation import gettext_lazy as _

from core.forms import BootstrapFormMixin


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    username = forms.EmailField(label=_('E-mail'), widget=forms.EmailInput(attrs={'autofocus': True}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs['autocomplete'] = 'email'
        self.fields['password'].widget.attrs['autocomplete'] = 'current-password'

    def clean_username(self):
        return self.cleaned_data['username'].lower()


class ResetPasswordForm(BootstrapFormMixin, PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].label = _('E-mail')
        self.fields['email'].widget.attrs['autofocus'] = True


class NewPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass


class ChangePasswordForm(BootstrapFormMixin, PasswordChangeForm):
    pass
