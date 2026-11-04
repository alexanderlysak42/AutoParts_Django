import re

from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _

phone_validator = RegexValidator(r'^\+380\d{9}$', _('Enter the phone number in the format +380XXXXXXXXX.'))


def normalize_phone(value):
    digits = re.sub(r'[\s\-()]', '', value or '')
    if re.fullmatch(r'0\d{9}', digits):
        return f'+38{digits}'
    if re.fullmatch(r'380\d{9}', digits):
        return f'+{digits}'
    return digits
