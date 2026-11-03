from decimal import Decimal

from django.db.models import Sum

from core.choices import PaymentMethod
from orders.models import Order

from .models import CustomerPayment


def get_credit_exposure(customer):
    orders = Order.objects.filter(customer=customer, payment_method=PaymentMethod.DEFERRED).exclude(
        status=Order.Status.CANCELLED
    )
    ordered = orders.aggregate(total=Sum('total'))['total'] or Decimal('0')
    paid = CustomerPayment.objects.filter(order__in=orders).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    return max(ordered - paid, Decimal('0'))


def get_free_credit(customer):
    return max(customer.credit_limit - get_credit_exposure(customer), Decimal('0'))
