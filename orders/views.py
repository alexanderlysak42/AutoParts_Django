from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from catalog.models import Part
from core.choices import DeliveryMethod
from customers.selectors import get_request_customer
from finance.services import get_free_credit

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
    delivery_method = form['delivery_method'].value()
    delivery_cost = get_delivery_cost(delivery_method, items_total)
    context = {
        'form': form,
        'errors': errors,
        'lines': lines,
        'items_total': items_total,
        'delivery_cost': delivery_cost,
        'courier': DeliveryMethod.COURIER,
        'courier_cost': get_delivery_cost(DeliveryMethod.COURIER, items_total),
        'total': items_total + delivery_cost,
        'free_credit': get_free_credit(customer) if can_use_deferred_payment(customer) else None,
    }
    return render(request, 'orders/checkout.html', context)


def order_placed(request, pk):
    customer = get_request_customer(request)
    if customer is None:
        return redirect_to_login(request.get_full_path())
    order = get_object_or_404(Order.objects.prefetch_related('items__part'), pk=pk, customer=customer)
    return render(request, 'orders/placed.html', {'order': order})
