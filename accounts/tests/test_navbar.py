import re

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from customers.services import register_customer

PASSWORD = 'Str0ng-pass-phrase'
pytestmark = pytest.mark.django_db


def navbar(client, url_name):
    html = client.get(reverse(url_name)).content.decode()
    return re.search(r'<nav class="navbar.*?</nav>', html, re.S).group()


def test_guest_sees_login_and_register(client):
    html = navbar(client, 'login')

    assert reverse('login') in html
    assert reverse('register') in html
    assert reverse('logout') not in html
    assert f'class="nav-link active" href="{reverse("login")}"' in html


def test_client_sees_cabinet_and_logout(client):
    user = register_customer(
        email='ivan@example.com', password=PASSWORD, customer_type='person', first_name='Ivan', last_name='P'
    )
    client.force_login(user)

    html = navbar(client, 'cabinet')

    assert 'ivan@example.com' in html
    assert f'class="nav-link active" href="{reverse("cabinet")}"' in html
    assert f'action="{reverse("logout")}"' in html
    assert reverse('admin:index') not in html
    assert reverse('register') not in html


def test_staff_sees_admin_link(client):
    staff = get_user_model().objects.create_user('staff@example.com', PASSWORD, is_staff=True)
    client.force_login(staff)

    html = navbar(client, 'password_reset')

    assert reverse('admin:index') in html
    assert reverse('cabinet') not in html
