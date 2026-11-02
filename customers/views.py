from django.contrib.auth import login
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.generic import FormView

from accounts.permissions import role_required
from accounts.roles import CLIENT
from customers.forms import RegistrationForm
from customers.models import Customer
from customers.services import register_customer


class RegisterView(FormView):
    template_name = 'customers/register.html'
    form_class = RegistrationForm
    success_url = reverse_lazy('cabinet')

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('home')

        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        user = register_customer(**form.get_service_data())
        login(self.request, user)
        return super().form_valid(form)


@role_required(CLIENT)
def cabinet(request):
    customer = get_object_or_404(Customer, user=request.user)
    return render(request, 'customers/cabinet.html', {'customer': customer})
