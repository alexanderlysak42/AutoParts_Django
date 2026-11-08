from decimal import Decimal

import pytest
from django.utils import timezone

from core.testing import ship
from finance.models import CustomerPayment, CustomerRefund
from finance.services import get_credit_exposure, get_receivable
from orders.models import Order
from orders.services import change_order_status

pytestmark = pytest.mark.django_db


def test_paid_refund_after_cancellation(make_order, company, make_part, manager):
    part = make_part('A1', price='100.00')
    shipped = ship(make_order(company, {part.pk: 2}, payment_method='deferred'), manager)
    cancelled = make_order(company, {part.pk: 3}, payment_method='deferred')
    CustomerPayment.objects.create(
        customer=company, order=cancelled, amount=cancelled.total, method=CustomerPayment.Method.BANK_TRANSFER
    )
    change_order_status(cancelled, Order.Status.CANCELLED, manager, 'Not needed')

    assert get_receivable(company) == Decimal('0.00')
    assert get_credit_exposure(company) == shipped.total

    CustomerRefund.objects.filter(order=cancelled).update(
        status=CustomerRefund.Status.PAID, paid_on=timezone.localdate()
    )

    assert get_receivable(company) == shipped.total
    assert get_credit_exposure(company) == shipped.total
