import base64
import hashlib
import hmac
import io
import json
import urllib.parse
from decimal import Decimal
from unittest import mock

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.test import override_settings
from django.urls import reverse

from finance.models import CustomerPayment
from integrations import services
from integrations.models import PaymentTransaction
from integrations.payments import FAILURE, SUCCESS, MonobankProvider, WayForPayProvider
from orders.models import Order

pytestmark = pytest.mark.django_db

CALLBACK_URL = reverse('integrations:payment_callback')
MONO = override_settings(PAYMENT_PROVIDER='integrations.payments.MonobankProvider', MONOBANK_TOKEN='test-token')
WFP_ACCOUNT = 'test_merch_n1'
WFP_SECRET = 'flk3409refn54t54t*FNJRET'
WFP = override_settings(
    PAYMENT_PROVIDER='integrations.payments.WayForPayProvider',
    WAYFORPAY_MERCHANT_ACCOUNT=WFP_ACCOUNT,
    WAYFORPAY_SECRET_KEY=WFP_SECRET,
    WAYFORPAY_DOMAIN='www.market.ua',
)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def fake_urlopen(payload):
    return mock.patch(
        'integrations.payments.urllib.request.urlopen',
        return_value=FakeResponse(json.dumps(payload).encode()),
    )


def wfp_sign(*values):
    message = ';'.join(str(value) for value in values)
    return hmac.new(WFP_SECRET.encode(), message.encode(), hashlib.md5).hexdigest()


@pytest.fixture
def online_order(person, make_part, make_order):
    return make_order(person, {make_part('PAY-1', price='250.00').pk: 2}, payment_method='online')


@pytest.fixture
def payment_tx(online_order, person):
    return services.start_payment(online_order, person)


@pytest.fixture
def ec_key():
    return ec.generate_private_key(ec.SECP256R1())


def public_pem(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def mono_post(client, key, body):
    raw = json.dumps(body).encode()
    signature = base64.b64encode(key.sign(raw, ec.ECDSA(hashes.SHA256()))).decode()
    return client.post(CALLBACK_URL, raw, content_type='application/json', headers={'X-Sign': signature})


def mono_body(payment_tx, status='success'):
    return {
        'invoiceId': 'inv-1',
        'status': status,
        'amount': 50000,
        'finalAmount': 50000,
        'ccy': 980,
        'reference': payment_tx.reference,
    }


@MONO
def test_monobank_checkout_creates_invoice(person_client, online_order):
    invoice = {'invoiceId': 'inv-1', 'pageUrl': 'https://pay.mbnk.biz/inv-1'}

    with fake_urlopen(invoice) as urlopen:
        response = person_client.post(reverse('integrations:pay_order', args=[online_order.pk]))

    payment_tx = PaymentTransaction.objects.get(order=online_order)
    request = urlopen.call_args.args[0]
    sent = json.loads(request.data)
    assert response.url == 'https://pay.mbnk.biz/inv-1'
    assert payment_tx.external_id == 'inv-1'
    assert request.get_header('X-token') == 'test-token'
    assert sent['amount'] == 50000
    assert sent['ccy'] == 980
    assert sent['merchantPaymInfo']['reference'] == payment_tx.reference
    assert sent['webHookUrl'].endswith(CALLBACK_URL)


@MONO
def test_monobank_service_error_keeps_order(person_client, online_order):
    with mock.patch('integrations.payments.urllib.request.urlopen', side_effect=TimeoutError):
        response = person_client.post(reverse('integrations:pay_order', args=[online_order.pk]))

    assert response.url == reverse('cabinet_order', args=[online_order.pk])
    online_order.refresh_from_db()
    assert online_order.status == Order.Status.AWAITING_PAYMENT


@MONO
def test_monobank_webhook_registers_payment(client, payment_tx, online_order, ec_key):
    with mock.patch.object(MonobankProvider, 'public_key', return_value=public_pem(ec_key)):
        response = mono_post(client, ec_key, mono_body(payment_tx))

    assert response.status_code == 200
    online_order.refresh_from_db()
    payment = CustomerPayment.objects.get(order=online_order)
    assert online_order.status == Order.Status.PAID
    assert payment.amount == Decimal('500.00')
    assert payment.external_transaction_id == 'inv-1'


@MONO
def test_monobank_forged_webhook_is_rejected(client, payment_tx, ec_key):
    other_key = ec.generate_private_key(ec.SECP256R1())

    with mock.patch.object(MonobankProvider, 'public_key', return_value=public_pem(ec_key)) as public_key:
        response = mono_post(client, other_key, mono_body(payment_tx))

    assert response.status_code == 400
    assert public_key.call_count == 2
    assert not CustomerPayment.objects.exists()


@MONO
def test_monobank_status_by_invoice(payment_tx):
    payment_tx.external_id = 'inv-1'

    with fake_urlopen(mono_body(payment_tx, status='expired')) as urlopen:
        result = MonobankProvider().fetch_status(payment_tx)

    assert result.status == FAILURE
    assert 'invoiceId=inv-1' in urlopen.call_args.args[0].full_url


@MONO
def test_monobank_status_without_invoice_is_none(payment_tx):
    assert MonobankProvider().fetch_status(payment_tx) is None


def wfp_callback(payment_tx, status='Approved', **overrides):
    body = {
        'merchantAccount': WFP_ACCOUNT,
        'orderReference': payment_tx.reference,
        'amount': 500.0,
        'currency': 'UAH',
        'authCode': '541963',
        'cardPan': '41****8217',
        'transactionStatus': status,
        'reasonCode': 1100,
        **overrides,
    }
    body['merchantSignature'] = wfp_sign(
        body['merchantAccount'],
        body['orderReference'],
        body['amount'],
        body['currency'],
        body['authCode'],
        body['cardPan'],
        body['transactionStatus'],
        body['reasonCode'],
    )
    return body


@WFP
def test_wayforpay_checkout_signature(person_client, online_order):
    response = person_client.post(reverse('integrations:pay_order', args=[online_order.pk]))

    fields = response.context['checkout'].fields
    expected = wfp_sign(
        WFP_ACCOUNT,
        'www.market.ua',
        fields['orderReference'],
        fields['orderDate'],
        '500.00',
        'UAH',
        fields['productName[]'],
        1,
        '500.00',
    )
    assert fields['merchantSignature'] == expected
    assert fields['amount'] == '500.00'
    assert fields['serviceUrl'].endswith(CALLBACK_URL)
    assert WFP_SECRET not in response.content.decode()


@WFP
def test_wayforpay_callback_registers_payment(client, payment_tx, online_order):
    response = client.post(CALLBACK_URL, json.dumps(wfp_callback(payment_tx)), content_type='application/json')

    answer = response.json()
    assert answer['status'] == 'accept'
    assert answer['signature'] == wfp_sign(payment_tx.reference, 'accept', answer['time'])
    online_order.refresh_from_db()
    payment = CustomerPayment.objects.get(order=online_order)
    assert online_order.status == Order.Status.PAID
    assert payment.external_transaction_id == payment_tx.reference


@WFP
def test_wayforpay_callback_as_form_key(client, payment_tx, online_order):
    raw = urllib.parse.quote(json.dumps(wfp_callback(payment_tx)))

    response = client.post(CALLBACK_URL, raw, content_type='application/x-www-form-urlencoded')

    assert response.status_code == 200
    online_order.refresh_from_db()
    assert online_order.status == Order.Status.PAID


@WFP
def test_wayforpay_forged_callback_is_rejected(client, payment_tx):
    body = wfp_callback(payment_tx)
    body['amount'] = 5.0

    response = client.post(CALLBACK_URL, json.dumps(body), content_type='application/json')

    assert response.status_code == 400
    assert not CustomerPayment.objects.exists()


@WFP
def test_wayforpay_declined_payment(client, payment_tx):
    client.post(CALLBACK_URL, json.dumps(wfp_callback(payment_tx, status='Declined')), content_type='application/json')

    payment_tx.refresh_from_db()
    assert payment_tx.status == PaymentTransaction.Status.FAILURE


@WFP
def test_wayforpay_check_status(payment_tx):
    with fake_urlopen(wfp_callback(payment_tx)) as urlopen:
        result = WayForPayProvider().fetch_status(payment_tx)

    sent = json.loads(urlopen.call_args.args[0].data)
    assert result.status == SUCCESS
    assert result.amount == Decimal('500.00')
    assert sent['transactionType'] == 'CHECK_STATUS'
    assert sent['merchantSignature'] == wfp_sign(WFP_ACCOUNT, payment_tx.reference)


@WFP
def test_wayforpay_unknown_order_status_is_none(payment_tx):
    with fake_urlopen({'reason': 'Order not found', 'reasonCode': 1112}):
        assert WayForPayProvider().fetch_status(payment_tx) is None
