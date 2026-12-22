"""Django settings for autoparts project."""

import os
from decimal import Decimal
from pathlib import Path

from django.utils.translation import gettext_lazy as _
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

load_dotenv(BASE_DIR / '.env')


SECRET_KEY = os.getenv('SECRET_KEY')


INSTALLED_APPS = [
    'unfold',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',
    'core',
    'references',
    'accounts',
    'customers',
    'catalog',
    'pricing',
    'purchasing',
    'orders',
    'warehouse',
    'finance',
    'integrations',
    'reports',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'core.middleware.DefaultLocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'autoparts.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'orders.context_processors.cart',
            ],
        },
    },
]

WSGI_APPLICATION = 'autoparts.wsgi.application'


DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.getenv('DB_NAME'),
        'USER': os.getenv('DB_USER'),
        'PASSWORD': os.getenv('DB_PASSWORD'),
        'HOST': os.getenv('DB_HOST', 'localhost'),
        'PORT': os.getenv('DB_PORT', '5432'),
    }
}


AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


LANGUAGE_CODE = 'en'

LANGUAGES = [
    ('en', _('English')),
    ('uk', _('Ukrainian')),
]

LOCALE_PATHS = [BASE_DIR / 'locale']

TIME_ZONE = 'Europe/Kyiv'

USE_THOUSAND_SEPARATOR = True

USE_I18N = True

USE_TZ = True


STATIC_URL = 'static/'

PRICE_IMPORT_MAX_SIZE = 5 * 1024 * 1024

PRICE_IMPORT_MAX_ROWS = 10000

DELIVERY_COST = Decimal('150.00')

FREE_DELIVERY_FROM = Decimal('3000.00')

DELIVERY_PROVIDER = os.getenv('DELIVERY_PROVIDER', 'integrations.delivery.FlatRateProvider')

DELIVERY_API_TIMEOUT = 5

DELIVERY_QUOTE_TTL = 60 * 60

DEFAULT_PART_WEIGHT_KG = Decimal('1.000')

NOVA_POSHTA_API_URL = 'https://api.novaposhta.ua/v2.0/json/'

NOVA_POSHTA_API_KEY = os.getenv('NOVA_POSHTA_API_KEY', '')

NOVA_POSHTA_SENDER_CITY_REF = os.getenv('NOVA_POSHTA_SENDER_CITY_REF', '')

NOVA_POSHTA_SERVICE_TYPE = os.getenv('NOVA_POSHTA_SERVICE_TYPE', 'WarehouseWarehouse')

RETURN_PERIOD_DAYS = 14

TRACKING_URL = 'https://novaposhta.ua/tracking/?cargo_number={number}'

NOVA_POSHTA_SENDER_REF = os.getenv('NOVA_POSHTA_SENDER_REF', '')

NOVA_POSHTA_SENDER_CONTACT_REF = os.getenv('NOVA_POSHTA_SENDER_CONTACT_REF', '')

NOVA_POSHTA_SENDER_ADDRESS_REF = os.getenv('NOVA_POSHTA_SENDER_ADDRESS_REF', '')

NOVA_POSHTA_SENDER_PHONE = os.getenv('NOVA_POSHTA_SENDER_PHONE', '')

NOVA_POSHTA_PAYER_TYPE = os.getenv('NOVA_POSHTA_PAYER_TYPE', 'Sender')

NOVA_POSHTA_PAYMENT_METHOD = os.getenv('NOVA_POSHTA_PAYMENT_METHOD', 'Cash')

NOVA_POSHTA_CARGO_DESCRIPTION = 'Автозапчастини'

PAYMENT_PROVIDER = os.getenv('PAYMENT_PROVIDER', 'integrations.payments.StubPaymentProvider')

PAYMENT_API_TIMEOUT = 10

LIQPAY_PUBLIC_KEY = os.getenv('LIQPAY_PUBLIC_KEY', '')

LIQPAY_PRIVATE_KEY = os.getenv('LIQPAY_PRIVATE_KEY', '')

LIQPAY_SANDBOX = os.getenv('LIQPAY_SANDBOX', '1') == '1'

LIQPAY_CHECKOUT_URL = 'https://www.liqpay.ua/api/3/checkout'

LIQPAY_API_URL = 'https://www.liqpay.ua/api/request'

PUBLIC_BASE_URL = os.getenv('PUBLIC_BASE_URL', '')

MONOBANK_TOKEN = os.getenv('MONOBANK_TOKEN', '')

MONOBANK_API_URL = 'https://api.monobank.ua'

WAYFORPAY_MERCHANT_ACCOUNT = os.getenv('WAYFORPAY_MERCHANT_ACCOUNT', '')

WAYFORPAY_SECRET_KEY = os.getenv('WAYFORPAY_SECRET_KEY', '')

WAYFORPAY_DOMAIN = os.getenv('WAYFORPAY_DOMAIN', '')

WAYFORPAY_PAY_URL = 'https://secure.wayforpay.com/pay'

WAYFORPAY_API_URL = 'https://api.wayforpay.com/api'


UNFOLD = {
    'SITE_TITLE': 'AutoParts',
    'SITE_HEADER': 'AutoParts',
    'SITE_SUBHEADER': _('Administration'),
    'SITE_SYMBOL': 'car_repair',
    'SITE_URL': '/',
    'SHOW_LANGUAGES': True,
    'DASHBOARD_CALLBACK': 'core.dashboard.dashboard_callback',
    'SIDEBAR': {
        'show_search': True,
        'show_all_applications': True,
        'navigation': 'core.navigation.get_navigation',
    },
}


MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

AUTH_USER_MODEL = 'accounts.User'
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'home'
LOGOUT_REDIRECT_URL = 'login'

PDF_EXPORT_MAX_ROWS = 2000
