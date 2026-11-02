from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .services import get_home_url


@login_required
def home(request):
    return redirect(get_home_url(request.user))
