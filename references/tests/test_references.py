import pytest
from django.db.models import ProtectedError
from django.utils import translation

from core.choices import PaymentKind
from orders.forms import CheckoutForm
from orders.models import Order
from references.models import OrderStatus, PaymentMethod

pytestmark = pytest.mark.django_db


@pytest.fixture
def order(make_order, make_part, person):
    return make_order(person, {make_part('A1').pk: 1})


def test_initial_data_matches_order_statuses():
    assert set(OrderStatus.objects.values_list('code', flat=True)) == set(Order.Status.values)


def test_label_follows_language():
    method = PaymentMethod.objects.get(code='deferred')
    with translation.override('en'):
        assert method.label == 'Deferred payment'
    with translation.override('uk'):
        assert method.label == 'Відстрочка'


def test_label_falls_back_to_ukrainian():
    method = PaymentMethod.objects.create(code='crypto', kind=PaymentKind.ONLINE, name_uk='Криптовалюта')
    with translation.override('en'):
        assert method.label == 'Криптовалюта'


def test_inactive_method_hidden_at_checkout(person):
    PaymentMethod.objects.filter(code='online').update(is_active=False)

    form = CheckoutForm(customer=person)

    assert 'online' not in [method.code for method in form.fields['payment_method'].queryset]


def test_deferred_hidden_for_person(person):
    form = CheckoutForm(customer=person)

    assert not form.fields['payment_method'].queryset.filter(kind=PaymentKind.DEFERRED).exists()


def test_used_method_cannot_be_deleted(order):
    with pytest.raises(ProtectedError):
        order.payment_method.delete()


def test_renamed_status_shown_to_customer(order):
    status = OrderStatus.objects.get(code=order.status)
    status.name_en = 'Received by shop'
    status.save()

    with translation.override('en'):
        assert order.status_label == 'Received by shop'


def test_order_status_cannot_be_added(admin_client):
    assert admin_client.get('/admin/references/orderstatus/add/').status_code == 403


def test_kind_is_read_only_when_method_is_used(admin_client, order):
    response = admin_client.get(f'/admin/references/paymentmethod/{order.payment_method.pk}/change/')

    assert 'kind' not in response.context['adminform'].form.fields
