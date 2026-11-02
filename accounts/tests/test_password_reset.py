import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse

OLD_PASSWORD = 'Str0ng-pass!'
NEW_PASSWORD = 'N3w-str0ng-pass!'


@pytest.fixture
def user():
    return get_user_model().objects.create_user(email='ivan@example.com', password=OLD_PASSWORD)


def invalid_fields(html):
    inputs = re.findall(r'<input[^>]*>', html)
    return {re.search(r'name="(\w+)"', tag).group(1) for tag in inputs if 'is-invalid' in tag}


def request_reset(client, email='ivan@example.com'):
    return client.post(reverse('password_reset'), {'email': email})


def reset_link():
    return re.search(r'http://testserver(/accounts/reset/\S+/)', mail.outbox[-1].body).group(1)


def open_set_password_page(client):
    request_reset(client)
    return client.get(reset_link(), follow=True)


@pytest.mark.django_db
def test_login_page_links_to_reset(client):
    assert reverse('password_reset') in client.get(reverse('login')).content.decode()


@pytest.mark.django_db
def test_reset_form_is_rendered(client):
    response = client.get(reverse('password_reset'))

    assert response.status_code == 200
    assert 'name="email"' in response.content.decode()


@pytest.mark.django_db
def test_reset_sends_email(client, user):
    response = request_reset(client)

    assert response.status_code == 302
    assert response.url == reverse('password_reset_done')
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ['ivan@example.com']


@pytest.mark.django_db
def test_reset_email_is_case_insensitive(client, user):
    request_reset(client, 'IVAN@Example.com')

    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_reset_unknown_email_does_not_reveal_it(client):
    response = request_reset(client, 'nobody@example.com')

    assert response.status_code == 302
    assert response.url == reverse('password_reset_done')
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_reset_invalid_email_is_highlighted(client):
    response = request_reset(client, 'not-an-email')

    assert response.status_code == 200
    assert invalid_fields(response.content.decode()) == {'email'}


@pytest.mark.django_db
def test_done_page_is_rendered(client):
    response = client.get(reverse('password_reset_done'))

    assert response.status_code == 200
    assert 'Check your e-mail' in response.content.decode()


@pytest.mark.django_db
def test_full_reset_flow(client, user):
    response = open_set_password_page(client)
    assert response.status_code == 200
    assert response.context['validlink']

    response = client.post(
        response.redirect_chain[-1][0],
        {'new_password1': NEW_PASSWORD, 'new_password2': NEW_PASSWORD},
        follow=True,
    )

    assert response.redirect_chain[-1][0] == reverse('password_reset_complete')
    assert 'Password changed' in response.content.decode()
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)
    assert client.post(reverse('login'), {'username': user.email, 'password': NEW_PASSWORD}).status_code == 302


@pytest.mark.django_db
def test_new_passwords_mismatch(client, user):
    response = open_set_password_page(client)

    response = client.post(
        response.redirect_chain[-1][0],
        {'new_password1': NEW_PASSWORD, 'new_password2': 'Other-pass-123'},
    )

    assert response.status_code == 200
    assert invalid_fields(response.content.decode()) == {'new_password2'}
    user.refresh_from_db()
    assert user.check_password(OLD_PASSWORD)


@pytest.mark.django_db
def test_new_password_weak(client, user):
    response = open_set_password_page(client)

    response = client.post(response.redirect_chain[-1][0], {'new_password1': '1', 'new_password2': '1'})

    assert response.status_code == 200
    assert 'new_password2' in invalid_fields(response.content.decode())
    user.refresh_from_db()
    assert user.check_password(OLD_PASSWORD)


@pytest.mark.django_db
def test_invalid_link(client):
    response = client.get(reverse('password_reset_confirm', kwargs={'uidb64': 'MQ', 'token': 'bad-token'}))

    assert response.status_code == 200
    assert not response.context['validlink']
    assert reverse('password_reset') in response.content.decode()


@pytest.mark.django_db
def test_link_cannot_be_reused(client, user):
    request_reset(client)
    link = reset_link()
    response = client.get(link, follow=True)
    client.post(response.redirect_chain[-1][0], {'new_password1': NEW_PASSWORD, 'new_password2': NEW_PASSWORD})

    response = client.get(link, follow=True)

    assert not response.context['validlink']


@pytest.mark.django_db
def test_complete_page_is_rendered(client):
    response = client.get(reverse('password_reset_complete'))

    assert response.status_code == 200
    assert reverse('login') in response.content.decode()
