from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from catalog.models import Part
from core.choices import DeliveryKind
from customers.selectors import get_request_customer
from finance.services import get_free_credit
from integrations.delivery import DeliveryError, provider_requires_city
from integrations.services import can_pay_online
from references.models import DeliveryMethod

from .cart import Cart
from .forms import CheckoutForm
from .models import Cart as CartModel
from .models import Order
from .services import CheckoutError, can_use_deferred_payment, get_delivery_cost, place_order


def parse_quantity(value, default=1):
    try:
        return max(0, min(int(value), CartModel.MAX_QUANTITY))
    except TypeError, ValueError:
        return default


def safe_next(request, fallback):
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
        return next_url
    return fallback


def cart_detail(request):
    cart = Cart(request)
    for part in cart.remove_inactive():
        messages.warning(request, _('%(name)s is no longer sold and was removed from the cart.') % {'name': part.name})
    lines = cart.lines()
    return render(
        request,
        'orders/cart.html',
        {'lines': lines, 'total': Cart.total(lines), 'has_shortage': any(line.is_short for line in lines)},
    )


@require_POST
def cart_add(request, part_id):
    part = get_object_or_404(Part, pk=part_id, is_active=True)
    quantity = parse_quantity(request.POST.get('quantity'))
    if quantity:
        Cart(request).add(part.pk, quantity)
        messages.success(request, _('%(name)s added to the cart.') % {'name': part.name})
    return redirect(safe_next(request, reverse('orders:cart')))


@require_POST
def cart_update(request):
    cart = Cart(request)
    for part_id in cart.items():
        field = f'quantity_{part_id}'
        if field in request.POST:
            cart.set_quantity(part_id, parse_quantity(request.POST[field], default=0))
    messages.success(request, _('The cart has been updated.'))
    return redirect('orders:cart')


@require_POST
def cart_remove(request, part_id):
    Cart(request).remove(part_id)
    return redirect('orders:cart')


def checkout(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    customer = get_request_customer(request)
    if customer is None:
        messages.error(request, _('Only customers can place orders.'))
        return redirect('orders:cart')
    cart = Cart(request, customer)
    if cart.remove_inactive():
        messages.warning(request, _('Some parts are no longer sold and were removed from the cart.'))
    lines = cart.lines()
    if not lines:
        messages.info(request, _('Your cart is empty.'))
        return redirect('orders:cart')

    form = CheckoutForm(request.POST or None, customer=customer)
    errors = []
    if request.method == 'POST' and form.is_valid():
        try:
            order = place_order(customer, cart.items(), **form.cleaned_data)
        except CheckoutError as error:
            errors = error.messages
        else:
            return redirect('orders:placed', pk=order.pk)

    items_total = Cart.total(lines)
    weight = sum((line.part.weight_kg * line.quantity for line in lines), Decimal('0'))
    delivery_method = selected_delivery_method(form)
    try:
        delivery_cost = get_delivery_cost(delivery_method, items_total, weight, selected_city_ref(form))
    except DeliveryError:
        delivery_cost = Decimal('0.00')
    if provider_requires_city():
        courier_cost = delivery_cost
    else:
        courier_cost = settings.DELIVERY_COST if items_total < settings.FREE_DELIVERY_FROM else Decimal('0.00')
    courier_codes = DeliveryMethod.objects.filter(is_active=True, kind=DeliveryKind.COURIER).values_list(
        'code', flat=True
    )
    context = {
        'form': form,
        'errors': errors,
        'lines': lines,
        'items_total': items_total,
        'delivery_cost': delivery_cost,
        'courier_codes': ' '.join(courier_codes),
        'courier_cost': courier_cost,
        'total': items_total + delivery_cost,
        'free_credit': get_free_credit(customer) if can_use_deferred_payment(customer) else None,
    }
    return render(request, 'orders/checkout.html', context)


def selected_delivery_method(form):
    if form.is_bound and hasattr(form, 'cleaned_data'):
        return form.cleaned_data.get('delivery_method')
    return form.initial.get('delivery_method')


def selected_city_ref(form):
    if form.is_bound and hasattr(form, 'cleaned_data'):
        return form.cleaned_data.get('delivery_city_ref', '')
    return ''


def order_placed(request, pk):
    customer = get_request_customer(request)
    if customer is None:
        return redirect_to_login(request.get_full_path())
    order = get_object_or_404(
        Order.objects.select_related('payment_method', 'delivery_method').prefetch_related('items__part'),
        pk=pk,
        customer=customer,
    )
    return render(request, 'orders/placed.html', {'order': order, 'can_pay': can_pay_online(order)})
