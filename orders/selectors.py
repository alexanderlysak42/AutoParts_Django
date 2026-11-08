from django.db.models import Count, IntegerField, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.admin import DOCUMENT_NUMBER

from .models import CustomerReturn, Order, OrderItem
from .services import return_deadline

ACTIVE = 'active'
COMPLETED = 'completed'
CANCELLED = 'cancelled'
STATUS_GROUPS = {
    ACTIVE: ~Q(status__in=[Order.Status.COMPLETED, Order.Status.CANCELLED]),
    COMPLETED: Q(status=Order.Status.COMPLETED),
    CANCELLED: Q(status=Order.Status.CANCELLED),
}
ACTIVE_RETURN_STATUSES = (
    CustomerReturn.Status.REQUESTED,
    CustomerReturn.Status.APPROVED,
    CustomerReturn.Status.RECEIVED,
)


def customer_orders(customer, group=None, query=''):
    orders = (
        Order.objects.filter(customer=customer)
        .select_related('payment_method', 'delivery_method')
        .annotate(items_count=Count('items'))
    )
    if group in STATUS_GROUPS:
        orders = orders.filter(STATUS_GROUPS[group])
    query = query.strip()
    if query:
        match = DOCUMENT_NUMBER.fullmatch(query)
        orders = orders.filter(pk=int(match.group(1))) if match else orders.none()
    return orders.order_by('-ordered_at', '-id')


def with_returned(items):
    returned = (
        CustomerReturn.objects.filter(order_item=OuterRef('pk'))
        .exclude(status=CustomerReturn.Status.REJECTED)
        .values('order_item')
        .annotate(total=Sum('quantity'))
        .values('total')
    )
    return items.annotate(returned=Coalesce(Subquery(returned, output_field=IntegerField()), Value(0)))


def customer_order(customer, pk):
    items = with_returned(OrderItem.objects.select_related('part')).order_by('id')
    return get_object_or_404(
        Order.objects.select_related('payment_method', 'delivery_method').prefetch_related(
            Prefetch('items', queryset=items),
            'status_changes',
            'payments',
            Prefetch(
                'items__returns',
                queryset=CustomerReturn.objects.select_related('reason').order_by('-id'),
            ),
        ),
        pk=pk,
        customer=customer,
    )


def returnable_items(order):
    if not can_return_now(order):
        return []
    items = with_returned(order.items.select_related('part')).order_by('id')
    result = []
    for item in items:
        item.returnable = item.quantity - item.returned
        if item.returnable > 0:
            result.append(item)
    return result


def can_return_now(order):
    deadline = return_deadline(order)
    return deadline is not None and deadline >= timezone.localdate()


def can_request_return(order):
    return can_return_now(order) and any(item.quantity > item.returned for item in order.items.all())


def customer_returns(customer):
    return CustomerReturn.objects.filter(order_item__order__customer=customer).select_related(
        'order_item__order', 'order_item__part', 'reason'
    )


def active_returns(customer):
    return customer_returns(customer).filter(status__in=ACTIVE_RETURN_STATUSES)
