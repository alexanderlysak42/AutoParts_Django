import base64
import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.utils.module_loading import import_string
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)

SUCCESS = 'success'
FAILURE = 'failure'
PROCESSING = 'processing'


class PaymentProviderError(Exception):
    pass


class SignatureError(PaymentProviderError):
    pass


@dataclass(frozen=True)
class Checkout:
    url: str
    fields: dict = field(default_factory=dict)
    external_id: str = ''


@dataclass(frozen=True)
class PaymentResult:
    reference: str
    status: str
    amount: Decimal
    external_id: str = ''
    raw: dict = field(default_factory=dict)


def public_url(request, path):
    base = settings.PUBLIC_BASE_URL.rstrip('/')
    return f'{base}{path}' if base else request.build_absolute_uri(path)


def unexpected_response():
    return PaymentProviderError(_('The payment service returned an unexpected response.'))


def load_json(raw):
    return json.loads(raw, parse_float=str, parse_int=str)


def open_json(request):
    try:
        with urllib.request.urlopen(request, timeout=settings.PAYMENT_API_TIMEOUT) as response:
            return load_json(response.read())
    except urllib.error.HTTPError as error:
        logger.warning('Payment API %s returned HTTP %s', request.full_url, error.code)
        raise PaymentProviderError(_('The payment service returned an error.')) from error
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        logger.warning('Payment API %s failed: %s', request.full_url, error)
        raise PaymentProviderError(_('The payment service is temporarily unavailable. Try again later.')) from error


def to_amount(value, divisor=1):
    try:
        return (Decimal(str(value)) / divisor).quantize(Decimal('0.01'))
    except InvalidOperation as error:
        raise unexpected_response() from error


class StubPaymentProvider:
    code = 'stub'

    def checkout(self, transaction, request):
        return Checkout(url=reverse('integrations:stub_payment', args=[transaction.reference]))

    def parse_callback(self, request):
        raise PaymentProviderError(_('The test payment provider does not accept callbacks.'))

    def callback_response(self, result):
        return HttpResponse('OK')

    def fetch_status(self, transaction):
        return None


class LiqPayProvider:
    code = 'liqpay'
    SUCCESS_STATUSES = {'success'}
    FAILURE_STATUSES = {'failure', 'error', 'reversed'}
    LANGUAGES = {'uk', 'en'}

    def __init__(self):
        if not settings.LIQPAY_PUBLIC_KEY or not settings.LIQPAY_PRIVATE_KEY:
            raise PaymentProviderError(_('Online payment is not configured.'))
        self.public_key = settings.LIQPAY_PUBLIC_KEY
        self.private_key = settings.LIQPAY_PRIVATE_KEY

    def sign(self, data):
        digest = hashlib.sha1(f'{self.private_key}{data}{self.private_key}'.encode()).digest()
        return base64.b64encode(digest).decode()

    def encode(self, params):
        body = {'version': 3, 'public_key': self.public_key, **params}
        data = base64.b64encode(json.dumps(body).encode()).decode()
        return data, self.sign(data)

    def checkout(self, transaction, request):
        language = getattr(request, 'LANGUAGE_CODE', 'uk')
        params = {
            'action': 'pay',
            'amount': f'{transaction.amount:.2f}',
            'currency': 'UAH',
            'description': _('Payment for order %(number)s') % {'number': transaction.order.number},
            'order_id': transaction.reference,
            'language': language if language in self.LANGUAGES else 'uk',
            'result_url': public_url(request, reverse('integrations:payment_return', args=[transaction.reference])),
            'server_url': public_url(request, reverse('integrations:payment_callback')),
        }
        if settings.LIQPAY_SANDBOX:
            params['sandbox'] = '1'
        data, signature = self.encode(params)
        return Checkout(url=settings.LIQPAY_CHECKOUT_URL, fields={'data': data, 'signature': signature})

    def parse_callback(self, request):
        payload = request.POST.get('data', '')
        signature = request.POST.get('signature', '')
        if not payload or not hmac.compare_digest(self.sign(payload), signature):
            raise SignatureError(_('Invalid payment signature.'))
        try:
            body = json.loads(base64.b64decode(payload))
        except ValueError as error:
            raise PaymentProviderError(_('The payment service returned an unexpected response.')) from error
        return self.result(body)

    def callback_response(self, result):
        return HttpResponse('OK')

    def fetch_status(self, transaction):
        data, signature = self.encode({'action': 'status', 'order_id': transaction.reference})
        request = urllib.request.Request(
            settings.LIQPAY_API_URL,
            data=urllib.parse.urlencode({'data': data, 'signature': signature}).encode(),
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=settings.PAYMENT_API_TIMEOUT) as response:
                body = json.load(response)
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            logger.warning('LiqPay status request failed: %s', error)
            raise PaymentProviderError(_('The payment service is temporarily unavailable. Try again later.')) from error
        if body.get('result') == 'error' and not body.get('payment_id'):
            return None
        return self.result(body)

    def result(self, body):
        status = body.get('status', '')
        if status in self.SUCCESS_STATUSES or (status == 'sandbox' and settings.LIQPAY_SANDBOX):
            mapped = SUCCESS
        elif status in self.FAILURE_STATUSES:
            mapped = FAILURE
        else:
            mapped = PROCESSING
        reference = body.get('order_id')
        if not reference:
            raise PaymentProviderError(_('The payment service returned an unexpected response.'))
        if mapped == SUCCESS and body.get('currency', 'UAH') != 'UAH':
            raise PaymentProviderError(_('The payment service returned an unexpected response.'))
        try:
            amount = Decimal(str(body.get('amount', '0'))).quantize(Decimal('0.01'))
        except InvalidOperation as error:
            raise PaymentProviderError(_('The payment service returned an unexpected response.')) from error
        return PaymentResult(
            reference=str(reference),
            status=mapped,
            amount=amount,
            external_id=str(body.get('payment_id') or ''),
            raw=body,
        )


class MonobankProvider:
    code = 'monobank'
    CURRENCY = '980'
    SUCCESS_STATUSES = {'success'}
    FAILURE_STATUSES = {'failure', 'reversed', 'expired'}
    PUBLIC_KEY_CACHE = 'payments:monobank:pubkey'
    PUBLIC_KEY_TTL = 60 * 60 * 24

    def __init__(self):
        if not settings.MONOBANK_TOKEN:
            raise PaymentProviderError(_('Online payment is not configured.'))
        self.token = settings.MONOBANK_TOKEN

    def request(self, path, body=None):
        request = urllib.request.Request(
            f'{settings.MONOBANK_API_URL}{path}',
            data=json.dumps(body).encode() if body is not None else None,
            headers={'X-Token': self.token, 'Content-Type': 'application/json'},
            method='POST' if body is not None else 'GET',
        )
        return open_json(request)

    def checkout(self, transaction, request):
        body = self.request(
            '/api/merchant/invoice/create',
            {
                'amount': int(transaction.amount * 100),
                'ccy': int(self.CURRENCY),
                'merchantPaymInfo': {
                    'reference': transaction.reference,
                    'destination': _('Payment for order %(number)s') % {'number': transaction.order.number},
                },
                'redirectUrl': public_url(
                    request, reverse('integrations:payment_return', args=[transaction.reference])
                ),
                'webHookUrl': public_url(request, reverse('integrations:payment_callback')),
            },
        )
        try:
            return Checkout(url=body['pageUrl'], external_id=body['invoiceId'])
        except (KeyError, TypeError) as error:
            raise unexpected_response() from error

    def public_key(self, refresh=False):
        pem = None if refresh else cache.get(self.PUBLIC_KEY_CACHE)
        if pem is None:
            body = self.request('/api/merchant/pubkey')
            try:
                pem = base64.b64decode(body['key'])
            except (KeyError, TypeError, ValueError) as error:
                raise unexpected_response() from error
            cache.set(self.PUBLIC_KEY_CACHE, pem, self.PUBLIC_KEY_TTL)
        return pem

    def verify(self, raw, signature, refresh=False):
        try:
            key = serialization.load_pem_public_key(self.public_key(refresh))
            key.verify(signature, raw, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature, ValueError, TypeError:
            return False
        return True

    def parse_callback(self, request):
        try:
            signature = base64.b64decode(request.headers.get('X-Sign', ''), validate=True)
        except ValueError as error:
            raise SignatureError(_('Invalid payment signature.')) from error
        raw = request.body
        if not signature or not (self.verify(raw, signature) or self.verify(raw, signature, refresh=True)):
            raise SignatureError(_('Invalid payment signature.'))
        try:
            body = load_json(raw)
        except ValueError as error:
            raise unexpected_response() from error
        return self.result(body)

    def callback_response(self, result):
        return HttpResponse('OK')

    def fetch_status(self, transaction):
        if not transaction.external_id:
            return None
        query = urllib.parse.urlencode({'invoiceId': transaction.external_id})
        return self.result(self.request(f'/api/merchant/invoice/status?{query}'))

    def result(self, body):
        status = body.get('status', '')
        if status in self.SUCCESS_STATUSES:
            mapped = SUCCESS
        elif status in self.FAILURE_STATUSES:
            mapped = FAILURE
        else:
            mapped = PROCESSING
        reference = body.get('reference')
        if not reference:
            raise unexpected_response()
        if mapped == SUCCESS and str(body.get('ccy', self.CURRENCY)) != self.CURRENCY:
            raise unexpected_response()
        return PaymentResult(
            reference=str(reference),
            status=mapped,
            amount=to_amount(body.get('finalAmount') or body.get('amount') or 0, 100),
            external_id=str(body.get('invoiceId') or ''),
            raw=body,
        )


class WayForPayProvider:
    code = 'wayforpay'
    SUCCESS_STATUSES = {'Approved'}
    FAILURE_STATUSES = {'Declined', 'Expired', 'Refunded', 'Voided'}
    SIGNED_FIELDS = (
        'merchantAccount',
        'orderReference',
        'amount',
        'currency',
        'authCode',
        'cardPan',
        'transactionStatus',
        'reasonCode',
    )
    LANGUAGES = {'uk': 'UA', 'en': 'EN', 'ru': 'RU'}

    def __init__(self):
        if not (settings.WAYFORPAY_MERCHANT_ACCOUNT and settings.WAYFORPAY_SECRET_KEY and settings.WAYFORPAY_DOMAIN):
            raise PaymentProviderError(_('Online payment is not configured.'))
        self.account = settings.WAYFORPAY_MERCHANT_ACCOUNT
        self.secret_key = settings.WAYFORPAY_SECRET_KEY
        self.domain = settings.WAYFORPAY_DOMAIN

    def sign(self, *values):
        message = ';'.join('' if value is None else str(value) for value in values)
        return hmac.new(self.secret_key.encode(), message.encode(), hashlib.md5).hexdigest()

    def sign_response(self, body):
        return self.sign(*(body.get(name) for name in self.SIGNED_FIELDS))

    def checkout(self, transaction, request):
        amount = f'{transaction.amount:.2f}'
        order_date = str(int(transaction.created_at.timestamp()))
        product = _('Order %(number)s') % {'number': transaction.order.number}
        signature = self.sign(
            self.account, self.domain, transaction.reference, order_date, amount, 'UAH', product, 1, amount
        )
        return Checkout(
            url=settings.WAYFORPAY_PAY_URL,
            fields={
                'merchantAccount': self.account,
                'merchantAuthType': 'SimpleSignature',
                'merchantDomainName': self.domain,
                'merchantSignature': signature,
                'orderReference': transaction.reference,
                'orderDate': order_date,
                'amount': amount,
                'currency': 'UAH',
                'productName[]': product,
                'productCount[]': '1',
                'productPrice[]': amount,
                'language': self.LANGUAGES.get(getattr(request, 'LANGUAGE_CODE', 'uk'), 'UA'),
                'returnUrl': public_url(request, reverse('integrations:payment_return', args=[transaction.reference])),
                'serviceUrl': public_url(request, reverse('integrations:payment_callback')),
            },
        )

    def load(self, request):
        try:
            return load_json(request.body)
        except ValueError:
            pass
        if len(request.POST) == 1:
            try:
                return load_json(next(iter(request.POST)))
            except ValueError:
                pass
        raise unexpected_response()

    def parse_callback(self, request):
        body = self.load(request)
        signature = str(body.get('merchantSignature') or '')
        if body.get('merchantAccount') != self.account or not hmac.compare_digest(self.sign_response(body), signature):
            raise SignatureError(_('Invalid payment signature.'))
        return self.result(body)

    def callback_response(self, result):
        now = int(time.time())
        return JsonResponse(
            {
                'orderReference': result.reference,
                'status': 'accept',
                'time': now,
                'signature': self.sign(result.reference, 'accept', now),
            }
        )

    def fetch_status(self, transaction):
        payload = {
            'transactionType': 'CHECK_STATUS',
            'merchantAccount': self.account,
            'orderReference': transaction.reference,
            'merchantSignature': self.sign(self.account, transaction.reference),
            'apiVersion': 1,
        }
        request = urllib.request.Request(
            settings.WAYFORPAY_API_URL,
            data=json.dumps(payload).encode(),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        body = open_json(request)
        if not body.get('transactionStatus'):
            return None
        signature = str(body.get('merchantSignature') or '')
        if signature and not hmac.compare_digest(self.sign_response(body), signature):
            raise SignatureError(_('Invalid payment signature.'))
        return self.result(body)

    def result(self, body):
        status = body.get('transactionStatus', '')
        if status in self.SUCCESS_STATUSES:
            mapped = SUCCESS
        elif status in self.FAILURE_STATUSES:
            mapped = FAILURE
        else:
            mapped = PROCESSING
        reference = body.get('orderReference')
        if not reference:
            raise unexpected_response()
        if mapped == SUCCESS and body.get('currency', 'UAH') != 'UAH':
            raise unexpected_response()
        return PaymentResult(
            reference=str(reference),
            status=mapped,
            amount=to_amount(body.get('amount') or 0),
            raw=body,
        )


def get_payment_provider():
    return import_string(settings.PAYMENT_PROVIDER)()
