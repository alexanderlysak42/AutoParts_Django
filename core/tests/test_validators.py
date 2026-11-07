import pytest
from django.core.exceptions import ValidationError

from core.validators import normalize_phone, phone_validator


@pytest.mark.parametrize(
    ('raw', 'expected'),
    [
        ('+380 50 123-45-67', '+380501234567'),
        ('0501234567', '+380501234567'),
        ('380501234567', '+380501234567'),
        ('0048 601 234 567', '+48601234567'),
        ('+1 (212) 555-01-23', '+12125550123'),
        ('+44.20.7946.0958', '+442079460958'),
        ('', ''),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize('phone', ['+380501234567', '+48601234567', '+12125550123', '+4930123456'])
def test_valid_international_phone(phone):
    phone_validator(phone)


@pytest.mark.parametrize('phone', ['380501234567', '+0501234567', '+1234567', '+1234567890123456', '+38050abc4567'])
def test_invalid_phone(phone):
    with pytest.raises(ValidationError):
        phone_validator(phone)
