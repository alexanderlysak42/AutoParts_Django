from django.urls import reverse
from django.utils.translation import gettext as _

from orders.selectors import AWAITING_PAYMENT, NEEDS_PROCESSING, queue_counts


def dashboard_callback(request, context):
    if not request.user.has_perm('orders.change_order'):
        return context
    counts = queue_counts()
    orders_url = reverse('admin:orders_order_changelist')
    returns_url = reverse('admin:orders_customerreturn_changelist')
    context['sales_counters'] = [
        (_('Needs processing'), counts[NEEDS_PROCESSING], f'{orders_url}?queue={NEEDS_PROCESSING}'),
        (_('Awaiting payment'), counts[AWAITING_PAYMENT], f'{orders_url}?queue={AWAITING_PAYMENT}'),
        (_('Return requests'), counts['returns'], f'{returns_url}?review=requested'),
    ]
    return context
