import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from customers.services import register_customer

PASSWORD = 'Str0ng-pass-phrase'
pytestmark = pytest.mark.django_db


def test_index_is_root_url():
    assert reverse('index') == '/'


def test_guest_sees_register_and_login(client):
    response = client.get('/')

    html = response.content.decode()
    assert response.status_code == 200
    assert f'href="{reverse("register")}" class="btn' in html
    assert f'href="{reverse("login")}" class="btn' in html


def test_client_sees_cabinet_button(client):
    user = register_customer(
        email='ivan@example.com', password=PASSWORD, customer_type='person', first_name='Ivan', last_name='P'
    )
    client.force_login(user)

    html = client.get('/').content.decode()

    assert f'href="{reverse("cabinet")}" class="btn' in html
    assert f'href="{reverse("register")}" class="btn' not in html


def test_staff_sees_admin_button(client):
    staff = get_user_model().objects.create_user('staff@example.com', PASSWORD, is_staff=True)
    client.force_login(staff)

    html = client.get('/').content.decode()

    assert f'href="{reverse("admin:index")}" class="btn' in html


def test_navbar_brand_and_home_link(client):
    html = client.get('/').content.decode()

    assert f'class="navbar-brand fw-semibold" href="{reverse("index")}"' in html
    assert f'class="nav-link active" href="{reverse("index")}"' in html
