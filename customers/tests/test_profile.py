import pytest
from django.urls import reverse

from customers.models import Customer

pytestmark = pytest.mark.django_db


def post(client, **data):
    return client.post(reverse('cabinet_profile'), data)


def test_person_edits_profile(person_client, person):
    response = post(
        person_client,
        last_name='Shevchenko',
        first_name='Taras',
        middle_name='Hryhorovych',
        phone='050 123-45-67',
        delivery_address='Kyiv, Khreshchatyk 1',
    )

    assert response.status_code == 302
    person.refresh_from_db()
    person.user.refresh_from_db()
    assert (person.user.last_name, person.user.first_name, person.middle_name) == (
        'Shevchenko',
        'Taras',
        'Hryhorovych',
    )
    assert person.phone == '+380501234567'
    assert person.delivery_address == 'Kyiv, Khreshchatyk 1'


def test_company_edits_contacts(company_client, company):
    response = post(company_client, contact_person='Olena', phone='', delivery_address='Lviv')

    assert response.status_code == 302
    company.refresh_from_db()
    assert (company.contact_person, company.phone, company.delivery_address) == ('Olena', '', 'Lviv')


def test_company_form_has_no_name_fields(company_client):
    form = company_client.get(reverse('cabinet_profile')).context['form']

    assert set(form.fields) == {'contact_person', 'phone', 'delivery_address'}


def test_person_form_fields(person_client):
    form = person_client.get(reverse('cabinet_profile')).context['form']

    assert list(form.fields) == ['last_name', 'first_name', 'middle_name', 'phone', 'delivery_address']


def test_protected_fields_are_ignored(company_client, company):
    post(
        company_client,
        contact_person='Olena',
        delivery_address='Lviv',
        company_name='Hacked',
        edrpou='87654321',
        credit_limit='999999',
        type='person',
        email='other@example.com',
    )

    company.refresh_from_db()
    assert company.company_name == 'Company'
    assert company.edrpou == '12345678'
    assert company.type == Customer.Type.COMPANY
    assert company.user.email == 'company@example.com'
    assert str(company.credit_limit) == '1000.00'


@pytest.mark.parametrize('phone', ['12345', '+0501234567', 'phone'])
def test_invalid_phone(person_client, person, phone):
    response = post(person_client, last_name='A', first_name='B', phone=phone)

    assert response.status_code == 200
    assert 'Enter the phone number in international format, for example +380501234567.' in response.content.decode()


@pytest.mark.parametrize(
    ('phone', 'expected'),
    [('+48 601 234 567', '+48601234567'), ('0049 30 123456', '+4930123456')],
)
def test_foreign_phone(person_client, person, phone, expected):
    response = post(person_client, last_name='A', first_name='B', phone=phone)

    assert response.status_code == 302
    person.refresh_from_db()
    assert person.phone == expected


def test_required_names(person_client):
    response = post(person_client, last_name='', first_name='', phone='')

    assert set(response.context['form'].errors) == {'last_name', 'first_name'}


def test_profile_phone_is_used_at_checkout(person_client, person, make_part):
    post(person_client, last_name='A', first_name='B', phone='(067) 111 22 33')
    person_client.post(reverse('orders:cart_add', args=[make_part('A1').pk]))

    form = person_client.get(reverse('orders:checkout')).context['form']

    assert form['contact_phone'].value() == '+380671112233'


def test_password_change_page(person_client):
    response = person_client.get(reverse('password_change'))

    assert response.status_code == 200
    assert 'form-control' in response.content.decode()
    assert reverse('password_change') in person_client.get(reverse('cabinet_profile')).content.decode()
