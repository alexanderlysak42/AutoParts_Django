from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.urls import reverse

from accounts import roles
from core.testing import make_staff
from customers.models import Customer
from pricing.models import PriceGroup

pytestmark = pytest.mark.django_db


@pytest.fixture
def group():
    return PriceGroup.objects.create(name='Partners', discount_percent=Decimal('20'))


def test_person_cannot_have_group(person, group):
    person.price_group = group

    with pytest.raises(ValidationError):
        person.full_clean()
    with pytest.raises(IntegrityError):
        Customer.objects.filter(pk=person.pk).update(price_group=group)


def test_bulk_assign_skips_persons(admin_client, person, company, group):
    response = admin_client.post(
        reverse('admin:customers_customer_changelist'),
        {
            'action': 'assign_price_group',
            '_selected_action': [person.pk, company.pk],
            'apply': '1',
            'price_group': group.pk,
        },
        follow=True,
    )

    company.refresh_from_db()
    person.refresh_from_db()
    assert company.price_group == group
    assert person.price_group is None
    assert any('skipped' in str(message) for message in response.context['messages'])


def test_group_changes_catalog_price(company_client, company, group, make_part):
    part = make_part('A1', price='100.00')
    Customer.objects.filter(pk=company.pk).update(price_group=group)

    response = company_client.get(reverse('catalog:detail', args=[part.pk]), follow=True)

    assert response.context['part'].sale_price == Decimal('80.00')


def test_sales_manager_cannot_change_requisites(client, company):
    client.force_login(make_staff(roles.SALES_MANAGER))

    form = client.get(reverse('admin:customers_customer_change', args=[company.pk])).context['adminform'].form

    assert {'edrpou', 'type', 'user', 'credit_limit'}.isdisjoint(form.fields)
    assert 'price_group' in form.fields
