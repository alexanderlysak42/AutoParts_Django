from django.contrib.auth import views as auth_views
from django.urls import include, path

from . import views
from .forms import ChangePasswordForm, LoginForm, NewPasswordForm, ResetPasswordForm

urlpatterns = [
    path('home/', views.home, name='home'),
    path(
        'login/',
        auth_views.LoginView.as_view(form_class=LoginForm, redirect_authenticated_user=True),
        name='login',
    ),
    path(
        'password_reset/',
        auth_views.PasswordResetView.as_view(form_class=ResetPasswordForm),
        name='password_reset',
    ),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(form_class=NewPasswordForm),
        name='password_reset_confirm',
    ),
    path(
        'password_change/',
        auth_views.PasswordChangeView.as_view(form_class=ChangePasswordForm),
        name='password_change',
    ),
    path('', include('django.contrib.auth.urls')),
]
