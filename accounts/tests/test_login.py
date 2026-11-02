import re

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

PASSWORD = 'Str0ng-pass!'


@pytest.fixture
def url():
    return reverse('login')


@pytest.fixture
def user():
    return get_user_model().objects.create_user(email='ivan@example.com', password=PASSWORD)


def starred_fields(html):
    labels = re.findall(r'<label for="id_(\w+)"[^>]*>(.*?)</label>', html, re.S)
    return {name for name, body in labels if 'text-danger' in body}


def invalid_fields(html):
    inputs = re.findall(r'<input[^>]*>', html)
    return {re.search(r'name="(\w+)"', tag).group(1) for tag in inputs if 'is-invalid' in tag}


@pytest.mark.django_db
def test_form_is_rendered(client, url):
    response = client.get(url)

    html = response.content.decode()
    assert response.status_code == 200
    assert starred_fields(html) == {'username', 'password'}
    assert 'type="email"' in html
    assert reverse('register') in html


@pytest.mark.django_db
def test_login_success(client, url, user):
    response = client.post(url, {'username': 'ivan@example.com', 'password': PASSWORD})

    assert response.status_code == 302
    assert response.url == reverse('home')
    assert int(client.session['_auth_user_id']) == user.pk


@pytest.mark.django_db
def test_login_email_is_case_insensitive(client, url, user):
    response = client.post(url, {'username': 'IVAN@Example.com', 'password': PASSWORD})

    assert response.status_code == 302
    assert int(client.session['_auth_user_id']) == user.pk


@pytest.mark.django_db
def test_login_redirects_to_next(client, url, user):
    response = client.post(url, {'username': 'ivan@example.com', 'password': PASSWORD, 'next': reverse('cabinet')})

    assert response.url == reverse('cabinet')


@pytest.mark.django_db
def test_wrong_password(client, url, user):
    response = client.post(url, {'username': 'ivan@example.com', 'password': 'wrong'})

    assert response.status_code == 200
    assert response.context['form'].non_field_errors()
    assert 'alert-danger' in response.content.decode()
    assert '_auth_user_id' not in client.session


@pytest.mark.django_db
def test_empty_fields_are_highlighted(client, url):
    response = client.post(url, {'username': '', 'password': ''})

    assert response.status_code == 200
    assert invalid_fields(response.content.decode()) == {'username', 'password'}


@pytest.mark.django_db
def test_invalid_email_is_highlighted(client, url):
    response = client.post(url, {'username': 'not-an-email', 'password': PASSWORD})

    assert invalid_fields(response.content.decode()) == {'username'}


@pytest.mark.django_db
def test_authenticated_user_is_redirected(client, url, user):
    client.force_login(user)

    response = client.get(url)

    assert response.status_code == 302
    assert response.url == reverse('home')
