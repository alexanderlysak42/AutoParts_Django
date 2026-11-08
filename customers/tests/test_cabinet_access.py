import pytest
from django.urls import reverse

from core.testing import return_lines, ship
from orders.models import CustomerReturn
from orders.services import create_return_request

pytestmark = pytest.mark.django_db

PAGES = ['cabinet', 'cabinet_orders', 'cabinet_returns', 'cabinet_profile', 'cabinet_finance']


@pytest.fixture
def company_order(make_order, company, make_part, manager):
    order = ship(make_order(company, {make_part('A1').pk: 2}), manager)
    create_return_request(company, order, return_lines({order.items.get().pk: (1, 'defect')}))
    return order


@pytest.mark.parametrize('name', PAGES)
def test_guest_is_sent_to_login(client, name):
    response = client.get(reverse(name))

    assert response.status_code == 302
    assert response.url == f'{reverse("login")}?next={reverse(name)}'


@pytest.mark.parametrize('name', PAGES)
def test_staff_is_forbidden(client, manager, name):
    client.force_login(manager)

    assert client.get(reverse(name)).status_code == 403


@pytest.mark.parametrize(
    'name',
    ['cabinet_order', 'cabinet_order_return'],
)
def test_foreign_order_is_404(person_client, company_order, name):
    assert person_client.get(reverse(name, args=[company_order.pk])).status_code == 404


def test_foreign_return_is_not_listed(person_client, company_order):
    response = person_client.get(reverse('cabinet_returns'))

    assert CustomerReturn.objects.count() == 1
    assert list(response.context['page'].object_list) == []


def test_foreign_return_cannot_be_posted(person_client, company_order):
    item = company_order.items.get()

    response = person_client.post(
        reverse('cabinet_order_return', args=[company_order.pk]),
        {f'quantity_{item.pk}': '1', f'reason_{item.pk}': 'defect'},
    )

    assert response.status_code == 404
    assert CustomerReturn.objects.count() == 1


def test_orders_list_shows_only_own(person_client, person, company_order, make_order, make_part):
    own = make_order(person, {make_part('B2').pk: 1})

    response = person_client.get(reverse('cabinet_orders'))

    assert [order.pk for order in response.context['page'].object_list] == [own.pk]


def test_person_has_no_finance_page(person_client):
    response = person_client.get(reverse('cabinet_finance'))

    assert response.status_code == 404
    assert reverse('cabinet_finance') not in person_client.get(reverse('cabinet')).content.decode()


def test_company_sees_finance(company_client, company_order):
    response = company_client.get(reverse('cabinet_finance'))

    assert response.status_code == 200
    assert response.context['finance'].credit_limit == company_order.customer.credit_limit
    assert reverse('cabinet_finance') in company_client.get(reverse('cabinet')).content.decode()
