import logging
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import role_required
from accounts.roles import CLIENT
from customers.selectors import get_request_customer
from orders.cart import Cart
from orders.models import Order
from orders.services import get_delivery_cost
from references.models import DeliveryMethod

from . import delivery, services
from .models import PaymentTransaction
from .payments import (
    FAILURE,
    SUCCESS,
    PaymentProviderError,
    PaymentResult,
    SignatureError,
    StubPaymentProvider,
    get_payment_provider,
)

logger = logging.getLogger(__name__)


@require_GET
@role_required(CLIENT)
def city_search(request):
    try:
        cities = delivery.search_cities(request.GET.get('q', ''))
    except delivery.DeliveryError as error:
        return JsonResponse({'error': str(error)}, status=502)
    return JsonResponse({'cities': [{'ref': city.ref, 'name': city.name} for city in cities]})


@require_GET
@role_required(CLIENT)
def warehouse_search(request):
    try:
        warehouses = delivery.search_warehouses(request.GET.get('city_ref', ''), request.GET.get('q', ''))
    except delivery.DeliveryError as error:
        return JsonResponse({'error': str(error)}, status=502)
    return JsonResponse({'warehouses': [{'ref': item.ref, 'name': item.name} for item in warehouses]})


@require_GET
@role_required(CLIENT)
def delivery_quote(request):
    method = DeliveryMethod.objects.filter(code=request.GET.get('method', ''), is_active=True).first()
    customer = get_request_customer(request)
    lines = Cart(request, customer).lines()
    items_total = Cart.total(lines)
    weight = sum((line.part.weight_kg * line.quantity for line in lines), Decimal('0'))
    try:
        cost = get_delivery_cost(method, items_total, weight, request.GET.get('city_ref', ''))
    except delivery.DeliveryError as error:
        return JsonResponse({'error': str(error)}, status=502)
    return JsonResponse({'cost': f'{cost:.2f}'})


@require_POST
@role_required(CLIENT)
def pay_order(request, pk):
    customer = get_request_customer(request)
    order = get_object_or_404(Order, pk=pk, customer=customer)
    try:
        payment_tx = services.start_payment(order, customer)
        checkout = get_payment_provider().checkout(payment_tx, request)
    except PaymentProviderError as error:
        messages.error(request, str(error))
        return redirect('cabinet_order', pk=order.pk)
    if checkout.external_id:
        PaymentTransaction.objects.filter(pk=payment_tx.pk).update(external_id=checkout.external_id)
    if not checkout.fields:
        return redirect(checkout.url)
    return render(request, 'integrations/payment_redirect.html', {'checkout': checkout, 'order': order})


@csrf_exempt
@require_POST
def payment_callback(request):
    try:
        provider = get_payment_provider()
        result = provider.parse_callback(request)
        services.apply_payment_result(result)
    except SignatureError:
        logger.warning('Payment callback with an invalid signature from %s', request.META.get('REMOTE_ADDR'))
        return HttpResponseBadRequest()
    except PaymentProviderError as error:
        logger.error('Payment callback rejected: %s', error)
        return HttpResponseBadRequest()
    return provider.callback_response(result)


def show_payment_message(request, payment_tx):
    if payment_tx.status == PaymentTransaction.Status.SUCCESS:
        messages.success(request, _('Payment received. Thank you!'))
    elif payment_tx.status == PaymentTransaction.Status.FAILURE:
        messages.error(request, _('The payment was not completed. You can try again.'))
    else:
        messages.info(request, _('The payment is being processed. The order status will update shortly.'))


@csrf_exempt
def payment_return(request, reference):
    payment_tx = get_object_or_404(PaymentTransaction, reference=reference)
    try:
        payment_tx = services.sync_payment(payment_tx)
    except PaymentProviderError as error:
        messages.warning(request, str(error))
    show_payment_message(request, payment_tx)
    return redirect('cabinet_order', pk=payment_tx.order_id)


@role_required(CLIENT)
def stub_payment(request, reference):
    if not settings.DEBUG or not isinstance(get_payment_provider(), StubPaymentProvider):
        raise Http404
    customer = get_request_customer(request)
    payment_tx = get_object_or_404(
        PaymentTransaction.objects.select_related('order'), reference=reference, order__customer=customer
    )
    if request.method == 'POST':
        success = request.POST.get('outcome') == 'success'
        result = PaymentResult(
            reference=reference,
            status=SUCCESS if success else FAILURE,
            amount=payment_tx.amount,
            external_id=f'stub-{reference}' if success else '',
            raw={'outcome': request.POST.get('outcome', '')},
        )
        try:
            services.apply_payment_result(result)
        except PaymentProviderError as error:
            messages.error(request, str(error))
        return redirect('integrations:payment_return', reference=reference)
    return render(request, 'integrations/stub_payment.html', {'transaction': payment_tx})
