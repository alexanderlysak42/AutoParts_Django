from django.views.generic import FormView


class RegisterView(FormView):
    template_name = 'customers/register.html'