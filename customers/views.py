from django.contrib import messages
from django.contrib.auth import login
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.translation import gettext as _
from django.views.generic import FormView

from accounts.permissions import role_required
from accounts.roles import CLIENT
from core.choices import PaymentKind
from customers.forms import ProfileForm, RegistrationForm
from customers.models import Customer
from customers.services import register_customer
from finance.services import due_date, get_customer_finance, get_order_balance
from integrations.services import can_pay_online
from orders import selectors
from orders.forms import ReturnRequestForm
from orders.services import ReturnRequestError, create_return_request, return_deadline

ORDERS_PER_PAGE = 20
RETURNS_PER_PAGE = 20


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


def get_customer(request):
    return get_object_or_404(Customer.objects.select_related('user', 'price_group'), user=request.user)


def is_company(customer):
    return customer.type == Customer.Type.COMPANY


def render_cabinet(request, template, customer, section, context=None):
    return render(
        request,
        template,
        {'customer': customer, 'section': section, 'is_company': is_company(customer), **(context or {})},
    )


@role_required(CLIENT)
def cabinet(request):
    customer = get_customer(request)
    context = {
        'orders': selectors.customer_orders(customer)[:5],
        'returns': selectors.active_returns(customer).order_by('-id')[:5],
        'finance': get_customer_finance(customer) if is_company(customer) else None,
    }
    return render_cabinet(request, 'customers/cabinet.html', customer, 'dashboard', context)


@role_required(CLIENT)
def order_list(request):
    customer = get_customer(request)
    group = request.GET.get('status', '')
    query = request.GET.get('q', '')
    orders = selectors.customer_orders(customer, group, query)
    page = Paginator(orders, ORDERS_PER_PAGE).get_page(request.GET.get('page'))
    context = {'page': page, 'group': group, 'query': query, 'groups': status_groups()}
    return render_cabinet(request, 'customers/orders.html', customer, 'orders', context)


def status_groups():
    return [
        ('', _('All')),
        (selectors.ACTIVE, _('Active')),
        (selectors.COMPLETED, _('Completed')),
        (selectors.CANCELLED, _('Cancelled')),
    ]


@role_required(CLIENT)
def order_detail(request, pk):
    customer = get_customer(request)
    order = selectors.customer_order(customer, pk)
    context = {
        'order': order,
        'can_return': selectors.can_request_return(order),
        'return_deadline': return_deadline(order),
        'returns': [ret for item in order.items.all() for ret in item.returns.all()],
        'can_pay': can_pay_online(order),
    }
    if order.payment_method.kind == PaymentKind.DEFERRED:
        context['balance'] = get_order_balance(order)
        context['due_date'] = due_date(order, customer.payment_delay_days)
    return render_cabinet(request, 'customers/order_detail.html', customer, 'orders', context)


@role_required(CLIENT)
def order_return(request, pk):
    customer = get_customer(request)
    order = selectors.customer_order(customer, pk)
    items = selectors.returnable_items(order)
    if not items:
        messages.error(request, _('This order cannot be returned.'))
        return redirect('cabinet_order', pk=order.pk)
    form = ReturnRequestForm(request.POST or None, items=items)
    errors = []
    if request.method == 'POST' and form.is_valid():
        try:
            created = create_return_request(customer, order, form.lines(), form.cleaned_data['comment'])
        except ReturnRequestError as error:
            errors = error.messages
        else:
            numbers = ', '.join(ret.number for ret in created)
            messages.success(
                request,
                _('Return request %(numbers)s has been sent. A manager will review it.') % {'numbers': numbers},
            )
            return redirect('cabinet_order', pk=order.pk)
    context = {'order': order, 'form': form, 'errors': errors, 'return_deadline': return_deadline(order)}
    return render_cabinet(request, 'customers/order_return.html', customer, 'orders', context)


@role_required(CLIENT)
def return_list(request):
    customer = get_customer(request)
    returns = selectors.customer_returns(customer).order_by('-return_date', '-id')
    page = Paginator(returns, RETURNS_PER_PAGE).get_page(request.GET.get('page'))
    return render_cabinet(request, 'customers/returns.html', customer, 'returns', {'page': page})


@role_required(CLIENT)
def finance(request):
    customer = get_customer(request)
    if not is_company(customer):
        raise Http404
    context = {'finance': get_customer_finance(customer)}
    return render_cabinet(request, 'customers/finance.html', customer, 'finance', context)


@role_required(CLIENT)
def profile(request):
    customer = get_customer(request)
    form = ProfileForm(request.POST or None, instance=customer)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, _('Your contact details have been saved.'))
        return redirect('cabinet_profile')
    return render_cabinet(request, 'customers/profile.html', customer, 'profile', {'form': form})
