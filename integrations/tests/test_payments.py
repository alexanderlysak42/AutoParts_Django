import base64
import io
import json
from decimal import Decimal
from unittest import mock

import pytest
from django.test import override_settings
from django.urls import reverse

from finance.models import CustomerPayment
from integrations import services
from integrations.models import PaymentTransaction
from integrations.payments import SUCCESS, LiqPayProvider, PaymentProviderError, PaymentResult
from orders.models import Order
from orders.services import change_order_status

pytestmark = pytest.mark.django_db

LIQPAY = override_settings(
    PAYMENT_PROVIDER='integrations.payments.LiqPayProvider',
    LIQPAY_PUBLIC_KEY='sandbox_public',
    LIQPAY_PRIVATE_KEY='sandbox_private',
    LIQPAY_SANDBOX=True,
)
CALLBACK_URL = reverse('integrations:payment_callback')


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def signed(body):
    data = base64.b64encode(json.dumps(body).encode()).decode()
    return {'data': data, 'signature': LiqPayProvider().sign(data)}


def callback_body(payment_tx, status='success', **extra):
    return {
        'status': status,
        'order_id': payment_tx.reference,
        'amount': float(payment_tx.amount),
        'currency': 'UAH',
        'payment_id': 123456,
        **extra,
    }


@pytest.fixture
def online_order(person, make_part, make_order):
    return make_order(person, {make_part('PAY-1', price='250.00').pk: 2}, payment_method='online')


@pytest.fixture
def payment_tx(online_order, person):
    return services.start_payment(online_order, person)


def test_start_payment_moves_order_to_awaiting_payment(payment_tx, online_order):
    online_order.refresh_from_db()

    assert online_order.status == Order.Status.AWAITING_PAYMENT
    assert payment_tx.amount == Decimal('500.00')
    assert payment_tx.reference.startswith(f'order-{online_order.pk}-')
    assert payment_tx.status == PaymentTransaction.Status.CREATED


def test_on_delivery_order_cannot_be_paid_online(person, make_part, make_order):
    order = make_order(person, {make_part('PAY-2').pk: 1})

    with pytest.raises(PaymentProviderError):
        services.start_payment(order, person)


def test_other_customer_cannot_pay(online_order, company):
    with pytest.raises(PaymentProviderError):
        services.start_payment(online_order, company)


@LIQPAY
def test_checkout_data_is_signed(person_client, online_order):
    response = person_client.post(reverse('integrations:pay_order', args=[online_order.pk]))

    fields = response.context['checkout'].fields
    params = json.loads(base64.b64decode(fields['data']))
    payment_tx = PaymentTransaction.objects.get(order=online_order)
    assert fields['signature'] == LiqPayProvider().sign(fields['data'])
    assert params['action'] == 'pay'
    assert params['amount'] == '500.00'
    assert params['currency'] == 'UAH'
    assert params['order_id'] == payment_tx.reference
    assert params['sandbox'] == '1'
    assert params['server_url'].endswith(CALLBACK_URL)
    assert 'sandbox_private' not in response.content.decode()


@LIQPAY
def test_callback_registers_payment(client, payment_tx, online_order):
    response = client.post(CALLBACK_URL, signed(callback_body(payment_tx)))

    assert response.status_code == 200
    payment_tx.refresh_from_db()
    online_order.refresh_from_db()
    payment = CustomerPayment.objects.get(order=online_order)
    assert payment_tx.status == PaymentTransaction.Status.SUCCESS
    assert payment_tx.payment == payment
    assert payment.amount == Decimal('500.00')
    assert payment.method == CustomerPayment.Method.CARD
    assert payment.external_transaction_id == '123456'
    assert online_order.status == Order.Status.PAID


@LIQPAY
def test_sandbox_status_is_success_in_sandbox_mode(client, payment_tx):
    client.post(CALLBACK_URL, signed(callback_body(payment_tx, status='sandbox')))

    payment_tx.refresh_from_db()
    assert payment_tx.status == PaymentTransaction.Status.SUCCESS


@LIQPAY
@override_settings(LIQPAY_SANDBOX=False)
def test_sandbox_status_is_ignored_in_live_mode(client, payment_tx):
    client.post(CALLBACK_URL, signed(callback_body(payment_tx, status='sandbox')))

    payment_tx.refresh_from_db()
    assert payment_tx.status == PaymentTransaction.Status.PROCESSING
    assert not CustomerPayment.objects.exists()


@LIQPAY
def test_repeated_callback_registers_one_payment(client, payment_tx):
    data = signed(callback_body(payment_tx))

    client.post(CALLBACK_URL, data)
    client.post(CALLBACK_URL, data)

    assert CustomerPayment.objects.count() == 1


@LIQPAY
def test_invalid_signature_is_rejected(client, payment_tx):
    data = signed(callback_body(payment_tx))
    data['signature'] = 'forged'

    response = client.post(CALLBACK_URL, data)

    assert response.status_code == 400
    assert not CustomerPayment.objects.exists()


@LIQPAY
def test_failed_payment_can_be_retried(client, payment_tx, online_order):
    client.post(CALLBACK_URL, signed(callback_body(payment_tx, status='failure')))

    payment_tx.refresh_from_db()
    online_order.refresh_from_db()
    assert payment_tx.status == PaymentTransaction.Status.FAILURE
    assert online_order.status == Order.Status.AWAITING_PAYMENT
    assert services.can_pay_online(online_order)


@LIQPAY
def test_payment_for_cancelled_order_becomes_advance(client, payment_tx, online_order, manager):
    change_order_status(online_order, Order.Status.CANCELLED, manager, reason='Out of stock')

    client.post(CALLBACK_URL, signed(callback_body(payment_tx)))

    payment_tx.refresh_from_db()
    payment = CustomerPayment.objects.get()
    assert payment.order is None
    assert payment.amount == Decimal('500.00')
    assert payment_tx.status == PaymentTransaction.Status.SUCCESS
    assert payment_tx.error


@LIQPAY
def test_return_page_checks_status(client, payment_tx, online_order):
    result = PaymentResult(reference=payment_tx.reference, status=SUCCESS, amount=Decimal('500.00'), external_id='777')

    with mock.patch.object(LiqPayProvider, 'fetch_status', return_value=result):
        response = client.get(reverse('integrations:payment_return', args=[payment_tx.reference]))

    assert response.url == reverse('cabinet_order', args=[online_order.pk])
    online_order.refresh_from_db()
    assert online_order.status == Order.Status.PAID


@LIQPAY
def test_return_page_survives_service_error(client, payment_tx):
    with mock.patch.object(LiqPayProvider, 'fetch_status', side_effect=PaymentProviderError('down')):
        response = client.get(reverse('integrations:payment_return', args=[payment_tx.reference]))

    assert response.status_code == 302
    payment_tx.refresh_from_db()
    assert payment_tx.status == PaymentTransaction.Status.CREATED


@LIQPAY
def test_status_of_unpaid_order_is_none():
    body = {'result': 'error', 'status': 'error', 'err_code': 'payment_not_found'}

    with mock.patch(
        'integrations.payments.urllib.request.urlopen', return_value=FakeResponse(json.dumps(body).encode())
    ):
        assert LiqPayProvider().fetch_status(PaymentTransaction(reference='order-1-abcd')) is None


@override_settings(DEBUG=True)
def test_stub_payment_flow(person_client, online_order):
    response = person_client.post(reverse('integrations:pay_order', args=[online_order.pk]))
    payment_tx = PaymentTransaction.objects.get(order=online_order)
    assert response.url == reverse('integrations:stub_payment', args=[payment_tx.reference])

    person_client.post(response.url, {'outcome': 'success'})

    online_order.refresh_from_db()
    assert online_order.status == Order.Status.PAID
    assert CustomerPayment.objects.get(order=online_order).external_transaction_id == f'stub-{payment_tx.reference}'


def test_stub_page_is_hidden_without_debug(person_client, payment_tx):
    response = person_client.get(reverse('integrations:stub_payment', args=[payment_tx.reference]))

    assert response.status_code == 404
