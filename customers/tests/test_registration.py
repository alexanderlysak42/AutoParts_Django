import re

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse

from accounts.roles import CLIENT
from customers.models import Customer

PASSWORD = 'Str0ng-pass!'


@pytest.fixture
def url():
    return reverse('register')


def person_data(**overrides):
    data = {
        'customer_type': Customer.Type.PERSON,
        'email': 'ivan@example.com',
        'first_name': 'Ivan',
        'last_name': 'Petrenko',
        'password1': PASSWORD,
        'password2': PASSWORD,
    }
    data.update(overrides)
    return data


def company_data(**overrides):
    data = {
        'customer_type': Customer.Type.COMPANY,
        'email': 'office@acme.com',
        'company_name': 'ACME',
        'edrpou': '12345678',
        'contact_person': 'Petro',
        'password1': PASSWORD,
        'password2': PASSWORD,
    }
    data.update(overrides)
    return data


def starred_fields(html):
    labels = re.findall(r'<label for="id_(\w+)"[^>]*>(.*?)</label>', html, re.S)
    return {name for name, body in labels if 'text-danger' in body}


def invalid_fields(html):
    inputs = re.findall(r'<(?:input|select)[^>]*>', html)
    return {re.search(r'name="(\w+)"', tag).group(1) for tag in inputs if 'is-invalid' in tag}


@pytest.mark.django_db
def test_form_is_rendered(client, url):
    response = client.get(url)

    assert response.status_code == 200
    assert starred_fields(response.content.decode()) == {
        'customer_type',
        'email',
        'password1',
        'password2',
        'company_name',
        'edrpou',
        'contact_person',
        'first_name',
        'last_name',
    }


@pytest.mark.django_db
def test_person_registration(client, url):
    response = client.post(url, person_data())

    assert response.status_code == 302
    assert response.url == reverse('cabinet')
    user = get_user_model().objects.get(email='ivan@example.com')
    assert user.check_password(PASSWORD)
    assert user.first_name == 'Ivan'
    assert user.groups.filter(name=CLIENT).exists()
    customer = Customer.objects.get(user=user)
    assert customer.type == Customer.Type.PERSON
    assert customer.company_name == ''
    assert client.get(reverse('cabinet')).status_code == 200
    assert client.get(reverse('home')).url == reverse('cabinet')


@pytest.mark.django_db
def test_company_registration(client, url):
    response = client.post(url, company_data())

    assert response.status_code == 302
    customer = Customer.objects.get(user__email='office@acme.com')
    assert customer.type == Customer.Type.COMPANY
    assert customer.company_name == 'ACME'
    assert customer.edrpou == '12345678'
    assert customer.contact_person == 'Petro'


@pytest.mark.django_db
def test_person_ignores_company_fields(client, url):
    client.post(url, person_data(company_name='ACME', edrpou='12345678', contact_person='Petro'))

    customer = Customer.objects.get(user__email='ivan@example.com')
    assert customer.company_name == ''
    assert customer.edrpou == ''


@pytest.mark.django_db
def test_authenticated_user_is_redirected(client, url):
    client.post(url, person_data())

    response = client.get(url)

    assert response.status_code == 302
    assert response.url == reverse('home')


@pytest.mark.django_db
def test_passwords_mismatch(client, url):
    response = client.post(url, person_data(password2='Other-pass-123'))

    assert response.status_code == 200
    assert 'password2' in response.context['form'].errors
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_weak_password(client, url):
    response = client.post(url, person_data(password1='1', password2='1'))

    assert response.status_code == 200
    assert 'password1' in response.context['form'].errors
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_duplicate_email(client, url):
    get_user_model().objects.create_user(email='ivan@example.com', password=PASSWORD)

    response = client.post(url, person_data(email='IVAN@example.com'))

    assert response.status_code == 200
    assert 'email' in response.context['form'].errors
    assert get_user_model().objects.count() == 1


@pytest.mark.django_db
def test_duplicate_edrpou(client, url):
    client.post(url, company_data())
    client.logout()

    response = client.post(url, company_data(email='other@acme.com'))

    assert response.status_code == 200
    assert 'edrpou' in response.context['form'].errors
    assert Customer.objects.count() == 1


@pytest.mark.django_db
def test_invalid_edrpou(client, url):
    response = client.post(url, company_data(edrpou='123'))

    assert response.status_code == 200
    assert 'edrpou' in response.context['form'].errors


@pytest.mark.django_db
def test_company_requires_company_fields(client, url):
    data = company_data(company_name='', edrpou='', contact_person='')

    response = client.post(url, data)

    assert response.status_code == 200
    assert set(response.context['form'].errors) == {'company_name', 'edrpou', 'contact_person'}
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_invalid_fields_are_highlighted(client, url):
    data = company_data(company_name='', edrpou='', contact_person='', password2='nope')

    response = client.post(url, data)

    html = response.content.decode()
    assert invalid_fields(html) == {'company_name', 'edrpou', 'contact_person', 'password2'}
    assert 'This field is required.' in html
    assert 'Passwords do not match.' in html


@pytest.mark.django_db
def test_person_requires_names(client, url):
    response = client.post(url, person_data(first_name='', last_name=''))

    assert response.status_code == 200
    assert set(response.context['form'].errors) == {'first_name', 'last_name'}
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_invalid_edrpou_has_single_error(client, url):
    response = client.post(url, company_data(edrpou='123'))

    assert len(response.context['form'].errors['edrpou']) == 1


@pytest.mark.django_db
def test_database_rejects_invalid_customer():
    user = get_user_model().objects.create_user('a@example.com', PASSWORD)

    with pytest.raises(IntegrityError), transaction.atomic():
        Customer.objects.create(user=user, type='company', company_name='', edrpou='12345678', contact_person='x')
    with pytest.raises(IntegrityError), transaction.atomic():
        Customer.objects.create(user=user, type='person', edrpou='12345678')


@pytest.mark.django_db
def test_cabinet_access(client):
    response = client.get(reverse('cabinet'))
    assert response.url.startswith(reverse('login'))

    staff = get_user_model().objects.create_user('staff@example.com', PASSWORD, is_staff=True)
    client.force_login(staff)
    assert client.get(reverse('cabinet')).status_code == 403


@pytest.mark.django_db
def test_cabinet_shows_customer_and_logout(client, url):
    client.post(url, company_data())

    html = client.get(reverse('cabinet')).content.decode()

    assert 'ACME' in html
    assert f'action="{reverse("logout")}"' in html
