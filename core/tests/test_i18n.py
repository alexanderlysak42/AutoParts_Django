import pytest
from django.conf import settings
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_available_languages():
    assert [code for code, _ in settings.LANGUAGES] == ['en', 'uk']


def test_default_language_is_english(client):
    html = client.get(reverse('login')).content.decode()

    assert '<html lang="en">' in html
    assert 'Forgot password?' in html


@pytest.mark.parametrize(
    ('language', 'text'),
    [('uk', 'Забули пароль?'), ('en', 'Forgot password?')],
)
def test_switch_language(client, language, text):
    response = client.post(reverse('set_language'), {'language': language, 'next': reverse('login')})

    assert response.status_code == 302
    assert response.url == reverse('login')
    assert client.cookies[settings.LANGUAGE_COOKIE_NAME].value == language
    html = client.get(reverse('login')).content.decode()
    assert f'<html lang="{language}">' in html
    assert text in html


def test_browser_language_does_not_change_default(client):
    html = client.get(reverse('register'), headers={'accept-language': 'uk'}).content.decode()

    assert '<html lang="en">' in html


def test_form_errors_are_translated(client):
    client.post(reverse('set_language'), {'language': 'uk'})

    response = client.post(reverse('register'), {'customer_type': 'company', 'email': 'a@example.com'})

    html = response.content.decode()
    assert "Це поле обов'язкове." in html.replace('&#x27;', "'")


def test_navbar_has_language_switcher(client):
    html = client.get(reverse('index')).content.decode()

    assert f'action="{reverse("set_language")}"' in html
    for code, name in (('en', 'English'), ('uk', 'Українська')):
        assert f'value="{code}"' in html
        assert name in html


def test_admin_has_language_switcher(admin_client):
    html = admin_client.get(reverse('admin:index')).content.decode()

    assert f'action="{reverse("set_language")}"' in html
    for code in ('en', 'uk'):
        assert f'name="language" type="hidden" value="{code}"' in html


def test_admin_switch_language(admin_client):
    response = admin_client.post(reverse('set_language'), {'language': 'uk', 'next': reverse('admin:index')})

    assert response.url == reverse('admin:index')
    html = admin_client.get(reverse('admin:index')).content.decode()
    assert '<html lang="uk"' in html
    assert 'Постачальники' in html
