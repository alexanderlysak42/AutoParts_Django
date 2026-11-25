from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from core.forms import BootstrapFormMixin

LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCK_SECONDS = 15 * 60


def login_attempts_key(email):
    return f'login_attempts:{email}'


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    username = forms.EmailField(label=_('E-mail'), widget=forms.EmailInput(attrs={'autofocus': True}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs['autocomplete'] = 'email'
        self.fields['password'].widget.attrs['autocomplete'] = 'current-password'

    def clean_username(self):
        return self.cleaned_data['username'].lower()

    def clean(self):
        email = (self.data.get('username') or '').strip().lower()
        key = login_attempts_key(email)
        if email and cache.get(key, 0) >= LOGIN_MAX_ATTEMPTS:
            raise ValidationError(
                _('Too many failed sign-in attempts. Try again in %(minutes)d minutes.'),
                params={'minutes': LOGIN_LOCK_SECONDS // 60},
            )
        try:
            cleaned_data = super().clean()
        except ValidationError:
            if email:
                cache.set(key, cache.get(key, 0) + 1, LOGIN_LOCK_SECONDS)
            raise
        cache.delete(key)
        return cleaned_data


class ResetPasswordForm(BootstrapFormMixin, PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].label = _('E-mail')
        self.fields['email'].widget.attrs['autofocus'] = True


class NewPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass


class ChangePasswordForm(BootstrapFormMixin, PasswordChangeForm):
    pass
