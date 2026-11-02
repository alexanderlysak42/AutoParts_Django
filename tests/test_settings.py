import pytest
from django.conf import settings
from django.db import connection


def test_locale_settings():
    assert settings.LANGUAGE_CODE == 'en'
    assert settings.TIME_ZONE == 'Europe/Kyiv'


@pytest.mark.django_db
def test_db_connection():
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
        assert cursor.fetchone() == (1,)
