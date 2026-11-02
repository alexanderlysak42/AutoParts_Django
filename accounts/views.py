from django.shortcuts import redirect

from .services import get_home_url


def home(request):
    return redirect(get_home_url(request.user))
