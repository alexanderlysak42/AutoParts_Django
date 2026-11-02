from django.urls import reverse_lazy
from django.views.generic import FormView

from customers.forms import RegistrationForm


class RegisterView(FormView):
    template_name = 'customers/register.html'
    form_class = RegistrationForm
    success_url = reverse_lazy('cabinet')