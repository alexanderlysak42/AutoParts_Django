import re
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils.html import escape

from accounts.models import User
from orders.models import Cart, CartItem, Order

pytestmark = pytest.mark.django_db


@pytest.fixture
def filled_cart(person, make_part):
    part = make_part('A1', price='120.00', quantity=5)
    CartItem.objects.create(cart=Cart.objects.create(customer=person), part=part, quantity=2)
    return part


def checkout_post(client, **overrides):
    data = {
        'delivery_method': 'pickup',
        'payment_method': 'on_delivery',
        'contact_phone': '+380501234567',
        'delivery_address': '',
        'comment': '',
    }
    return client.post(reverse('orders:checkout'), {**data, **overrides})


def test_guest_is_sent_to_login(client, make_part):
    client.post(reverse('orders:cart_add', args=[make_part('A1').pk]))

    response = client.get(reverse('orders:checkout'))

    assert response.status_code == 302
    assert response.url == f'{reverse("login")}?next={reverse("orders:checkout")}'


def test_staff_cannot_checkout(client):
    staff = User.objects.create_user('staff@example.com', 'x', is_staff=True)
    client.force_login(staff)

    response = client.get(reverse('orders:checkout'))

    assert response.status_code == 302
    assert response.url == reverse('orders:cart')


def test_empty_cart_redirects_to_cart(person_client):
    response = person_client.get(reverse('orders:checkout'))

    assert response.url == reverse('orders:cart')


def test_checkout_form_is_prefilled(person_client, person, filled_cart):
    person.phone = '+380671112233'
    person.delivery_address = 'Lviv'
    person.save()

    response = person_client.get(reverse('orders:checkout'))

    form = response.context['form']
    assert form['contact_phone'].value() == '+380671112233'
    assert form['delivery_address'].value() == 'Lviv'
    assert 'deferred' not in dict(form.fields['payment_method'].choices)
    assert response.context['free_credit'] is None
    assert response.context['total'] == Decimal('240.00')


def test_company_sees_deferred_payment_and_free_limit(client, company, make_part):
    CartItem.objects.create(cart=Cart.objects.create(customer=company), part=make_part('A1'), quantity=1)
    client.force_login(company.user)

    response = client.get(reverse('orders:checkout'))

    assert 'deferred' in dict(response.context['form'].fields['payment_method'].choices)
    assert response.context['free_credit'] == Decimal('1000.00')


def test_place_order_redirects_and_resubmit_does_not_duplicate(person_client, filled_cart):
    response = checkout_post(person_client)

    order = Order.objects.get()
    assert response.status_code == 302
    assert response.url == reverse('orders:placed', args=[order.pk])
    page = person_client.get(response.url)
    assert order.number in page.content.decode()

    again = checkout_post(person_client)

    assert again.url == reverse('orders:cart')
    assert Order.objects.count() == 1


@pytest.mark.parametrize(
    ('overrides', 'field'),
    [
        ({'contact_phone': '050123456'}, 'contact_phone'),
        ({'contact_phone': '+0501234567'}, 'contact_phone'),
        ({'contact_phone': ''}, 'contact_phone'),
        ({'delivery_method': 'courier', 'delivery_address': ''}, 'delivery_address'),
        ({'payment_method': 'deferred'}, 'payment_method'),
        ({'comment': 'x' * 501}, 'comment'),
    ],
)
def test_invalid_form_keeps_data(person_client, filled_cart, overrides, field):
    response = checkout_post(person_client, **overrides)

    assert response.status_code == 200
    errors = response.context['form'].errors
    assert field in errors
    for error in errors[field]:
        assert escape(error) in response.content.decode()
    assert not Order.objects.exists()


def test_shortage_is_shown_on_checkout(person_client, filled_cart):
    CartItem.objects.update(quantity=9)

    response = checkout_post(person_client, comment='Keep me')

    assert response.status_code == 200
    assert response.context['errors'] == [f'{filled_cart.name} ({filled_cart.sku}): only 5 pcs. available.']
    assert response.context['form']['comment'].value() == 'Keep me'
    assert reverse('orders:cart') in response.content.decode()
    assert not Order.objects.exists()


def test_courier_cost_is_shown(person_client, filled_cart):
    response = checkout_post(person_client, delivery_method='courier', contact_phone='bad')

    assert response.context['delivery_cost'] == Decimal('150.00')
    assert response.context['total'] == Decimal('390.00')


def test_foreign_order_page_is_404(client, person_client, company, filled_cart):
    checkout_post(person_client)
    order = Order.objects.get()
    client.force_login(company.user)

    assert client.get(reverse('orders:placed', args=[order.pk])).status_code == 404


def test_guest_order_page_redirects_to_login(person_client, filled_cart):
    checkout_post(person_client)
    order = Order.objects.get()
    person_client.logout()

    response = person_client.get(reverse('orders:placed', args=[order.pk]))

    assert response.status_code == 302
    assert response.url.startswith(reverse('login'))


def test_navbar_shows_cart_count(client, make_part):
    client.post(reverse('orders:cart_add', args=[make_part('A1').pk]), {'quantity': 3})
    client.post(reverse('orders:cart_add', args=[make_part('B2').pk]), {'quantity': 2})

    html = client.get(reverse('catalog:list')).content.decode()

    navbar = re.search(r'<nav class="navbar.*?</nav>', html, re.S).group()
    assert reverse('orders:cart') in navbar
    assert re.search(r'<span class="badge[^"]*">5</span>', navbar)


def test_add_redirects_back(client, make_part):
    part = make_part('A1')

    response = client.post(reverse('orders:cart_add', args=[part.pk]), {'quantity': 1, 'next': part.get_absolute_url()})
    unsafe = client.post(reverse('orders:cart_add', args=[part.pk]), {'next': 'https://evil.example.com/'})

    assert response.url == part.get_absolute_url()
    assert unsafe.url == reverse('orders:cart')


@pytest.mark.parametrize('phone', ['+380501234567', '050 123-45-67', '(050) 123 45 67', '380501234567'])
def test_phone_is_normalized(person_client, filled_cart, phone):
    response = checkout_post(person_client, contact_phone=phone)

    assert response.status_code == 302
    assert Order.objects.get().contact_phone == '+380501234567'


def test_foreign_phone_at_checkout(person_client, filled_cart):
    response = checkout_post(person_client, contact_phone='+48 601 234 567')

    assert response.status_code == 302
    assert Order.objects.get().contact_phone == '+48601234567'


def test_profile_phone_is_prefilled_normalized(person_client, person, filled_cart):
    person.phone = '061 939-90-91'
    person.save()

    response = person_client.get(reverse('orders:checkout'))

    assert response.context['form']['contact_phone'].value() == '+380619399091'
