from decimal import Decimal

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from accounts.permissions import role_required
from accounts.roles import CLIENT
from customers.selectors import get_request_customer
from orders.cart import Cart
from orders.services import get_delivery_cost
from references.models import DeliveryMethod

from . import delivery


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
