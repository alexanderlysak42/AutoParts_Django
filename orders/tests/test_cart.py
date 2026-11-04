from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from catalog.models import Part
from core.testing import PASSWORD
from orders.cart import SESSION_KEY
from orders.models import Cart, CartItem

pytestmark = pytest.mark.django_db


def add(client, part, quantity=1):
    return client.post(reverse('orders:cart_add', args=[part.pk]), {'quantity': quantity})


def db_cart(customer):
    return dict(CartItem.objects.filter(cart__customer=customer).values_list('part_id', 'quantity'))


def test_guest_cart_lives_in_session(client, make_part):
    first, second = make_part('A1'), make_part('B2')

    response = add(client, first, 2)
    add(client, first, 3)
    add(client, second)

    assert response.status_code == 302
    assert client.session[SESSION_KEY] == {str(first.pk): 5, str(second.pk): 1}
    assert not CartItem.objects.exists()

    client.post(reverse('orders:cart_update'), {f'quantity_{first.pk}': '4', f'quantity_{second.pk}': '0'})
    assert client.session[SESSION_KEY] == {str(first.pk): 4}

    client.post(reverse('orders:cart_remove', args=[first.pk]))
    assert client.session[SESSION_KEY] == {}


def test_customer_cart_lives_in_database(person_client, person, make_part):
    first, second = make_part('A1'), make_part('B2')

    add(person_client, first, 2)
    add(person_client, first)
    add(person_client, second, 5)
    assert db_cart(person) == {first.pk: 3, second.pk: 5}
    assert SESSION_KEY not in person_client.session

    person_client.post(reverse('orders:cart_update'), {f'quantity_{first.pk}': '7', f'quantity_{second.pk}': '0'})
    assert db_cart(person) == {first.pk: 7}

    person_client.post(reverse('orders:cart_remove', args=[first.pk]))
    assert db_cart(person) == {}


def test_session_cart_is_merged_on_login(client, person, make_part):
    first, second = make_part('A1'), make_part('B2')
    add(client, first, 2)
    add(client, second)
    CartItem.objects.create(cart=Cart.objects.create(customer=person), part=first, quantity=3)

    response = client.post(reverse('login'), {'username': person.user.email, 'password': PASSWORD})

    assert response.status_code == 302
    assert db_cart(person) == {first.pk: 5, second.pk: 1}
    assert SESSION_KEY not in client.session


@pytest.mark.parametrize('logged_in', [False, True])
def test_quantity_is_limited_to_999(client, person, make_part, logged_in):
    part = make_part('A1')
    if logged_in:
        client.force_login(person.user)

    add(client, part, 998)
    add(client, part, 5)
    client.post(reverse('orders:cart_add', args=[part.pk]), {'quantity': '100000'})

    quantity = db_cart(person)[part.pk] if logged_in else client.session[SESSION_KEY][str(part.pk)]
    assert quantity == 999


def test_invalid_quantity_is_ignored(client, make_part):
    part = make_part('A1')

    add(client, part, 0)
    add(client, part, -3)

    assert client.session.get(SESSION_KEY, {}) == {}


def test_inactive_part_cannot_be_added(client, make_part):
    part = make_part('A1', is_active=False)

    assert add(client, part).status_code == 404


def test_inactive_part_is_removed_from_cart(person_client, person, make_part):
    active, retired = make_part('A1'), make_part('B2')
    add(person_client, active)
    add(person_client, retired)
    Part.objects.filter(pk=retired.pk).update(is_active=False)

    response = person_client.get(reverse('orders:cart'))

    assert [line.part.pk for line in response.context['lines']] == [active.pk]
    assert db_cart(person) == {active.pk: 1}
    messages = [str(message) for message in response.context['messages']]
    assert any(retired.name in message for message in messages)


def test_cart_uses_customer_price(client, company, make_part):
    part = make_part('A1', price='200.00')
    client.force_login(company.user)
    add(client, part, 3)

    response = client.get(reverse('orders:cart'))

    line = response.context['lines'][0]
    assert line.price == Decimal('180.00')
    assert line.line_total == Decimal('540.00')
    assert response.context['total'] == Decimal('540.00')


def test_cart_shows_shortage(person_client, make_part):
    part = make_part('A1', quantity=2)
    add(person_client, part, 5)

    response = person_client.get(reverse('orders:cart'))

    line = response.context['lines'][0]
    assert (line.available, line.is_short) == (2, True)
    assert response.context['has_shortage']
    assert 'Only 2 pcs. available' in response.content.decode()


def test_queries_do_not_grow_with_lines(person_client, make_part):
    parts = [make_part(f'P{number}') for number in range(6)]
    add(person_client, parts[0])

    with CaptureQueriesContext(connection) as one_line:
        person_client.get(reverse('orders:cart'))
    for part in parts[1:]:
        add(person_client, part)
    with CaptureQueriesContext(connection) as many_lines:
        response = person_client.get(reverse('orders:cart'))

    assert len(response.context['lines']) == 6
    assert len(many_lines) == len(one_line)


def test_changes_require_post(client, make_part):
    part = make_part('A1')

    assert client.get(reverse('orders:cart_add', args=[part.pk])).status_code == 405
    assert client.get(reverse('orders:cart_update')).status_code == 405
    assert client.get(reverse('orders:cart_remove', args=[part.pk])).status_code == 405
