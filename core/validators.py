import re

from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _

PHONE_PLACEHOLDER = '+380501234567'

PHONE_HELP_TEXT = _('International format: + country code and number.')

phone_validator = RegexValidator(
    r'^\+[1-9]\d{7,14}$',
    _('Enter the phone number in international format, for example +380501234567.'),
)


def normalize_phone(value):
    phone = re.sub(r'[\s\-().]', '', value or '')
    if phone.startswith('00'):
        phone = f'+{phone[2:]}'
    if re.fullmatch(r'0\d{9}', phone):
        return f'+38{phone}'
    if re.fullmatch(r'380\d{9}', phone):
        return f'+{phone}'
    return phone
