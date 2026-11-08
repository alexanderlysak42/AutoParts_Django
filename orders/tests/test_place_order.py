from decimal import Decimal

import pytest
from django.test import override_settings

from customers.models import Customer
from finance.models import CustomerPayment
from finance.services import get_credit_exposure, get_free_credit
from orders.models import Cart, CartItem, Order, OrderItem
from orders.services import CheckoutError
from warehouse.models import Stock

pytestmark = pytest.mark.django_db


def reserved(part):
    return Stock.objects.get(part=part).reserved


def test_order_is_placed(make_order, company, make_part):
    first, second = make_part('A1', price='200.00'), make_part('B2', price='50.00', quantity=3)
    cart = Cart.objects.create(customer=company)
    CartItem.objects.create(cart=cart, part=first, quantity=2)

    order = make_order(company, {first.pk: 2, second.pk: 3}, comment='  Call before  ')

    assert order.status == Order.Status.NEW
    assert order.number == f'З-{order.pk:06d}'
    assert order.contact_phone == '+380501234567'
    assert order.comment == 'Call before'
    prices = dict(OrderItem.objects.filter(order=order).values_list('part_id', 'sale_price'))
    assert prices == {first.pk: Decimal('180.00'), second.pk: Decimal('45.00')}
    assert order.delivery_cost == Decimal('0.00')
    assert order.total == Decimal('495.00')
    assert (reserved(first), reserved(second)) == (2, 3)
    assert Stock.objects.get(part=second).quantity == 3
    assert not CartItem.objects.filter(cart__customer=company).exists()


def test_profile_phone_and_address_are_filled(make_order, person, make_part):
    part = make_part('A1')

    make_order(person, {part.pk: 1}, delivery_method='courier', delivery_address=' Kyiv, Khreshchatyk 1 ')

    person.refresh_from_db()
    assert person.phone == '+380501234567'
    assert person.delivery_address == 'Kyiv, Khreshchatyk 1'


def test_profile_phone_is_not_overwritten(make_order, person, make_part):
    Customer.objects.filter(pk=person.pk).update(phone='+380671112233')
    person.refresh_from_db()

    make_order(person, {make_part('A1').pk: 1})

    person.refresh_from_db()
    assert person.phone == '+380671112233'


@override_settings(DELIVERY_COST=Decimal('150.00'), FREE_DELIVERY_FROM=Decimal('3000.00'))
@pytest.mark.parametrize(('price', 'delivery'), [('1000.00', '150.00'), ('3000.00', '0.00')])
def test_courier_delivery_cost(make_order, person, make_part, price, delivery):
    part = make_part('A1', price=price)

    order = make_order(person, {part.pk: 1}, delivery_method='courier', delivery_address='Kyiv')

    assert order.delivery_cost == Decimal(delivery)
    assert order.total == Decimal(price) + Decimal(delivery)


def test_pickup_has_no_address_and_no_delivery_cost(make_order, person, make_part):
    order = make_order(person, {make_part('A1').pk: 1}, delivery_address='Kyiv')

    assert (order.delivery_cost, order.delivery_address) == (Decimal('0.00'), '')


def test_courier_without_address_is_rejected(make_order, person, make_part):
    with pytest.raises(CheckoutError) as error:
        make_order(person, {make_part('A1').pk: 1}, delivery_method='courier', delivery_address='  ')

    assert error.value.messages == ['Enter a delivery address.']
    assert not Order.objects.exists()


def test_shortage_shows_available_quantity(make_order, person, make_part):
    enough, short = make_part('A1', quantity=5), make_part('B2', quantity=3)
    Stock.objects.filter(part=short).update(reserved=1)

    with pytest.raises(CheckoutError) as error:
        make_order(person, {enough.pk: 5, short.pk: 3})

    assert error.value.messages == [f'{short.name} ({short.sku}): only 2 pcs. available.']
    assert not Order.objects.exists()
    assert (reserved(enough), reserved(short)) == (0, 1)


def test_part_without_stock_is_short(make_order, person, make_part):
    part = make_part('A1')
    Stock.objects.filter(part=part).delete()

    with pytest.raises(CheckoutError) as error:
        make_order(person, {part.pk: 1})

    assert 'only 0 pcs. available' in error.value.messages[0]


def test_inactive_part_is_rejected(make_order, person, make_part):
    part = make_part('A1', is_active=False)

    with pytest.raises(CheckoutError) as error:
        make_order(person, {part.pk: 1})

    assert error.value.messages == [f'Part #{part.pk} is no longer sold.']
    assert not Order.objects.exists()


def test_empty_cart_is_rejected(make_order, person):
    with pytest.raises(CheckoutError):
        make_order(person, {})


def test_deferred_payment_within_limit(make_order, company, make_part):
    part = make_part('A1', price='500.00')

    order = make_order(company, {part.pk: 2}, payment_method='deferred')

    assert order.total == Decimal('900.00')
    assert get_credit_exposure(company) == Decimal('900.00')
    assert get_free_credit(company) == Decimal('100.00')


def test_deferred_payment_over_limit(make_order, company, make_part):
    part = make_part('A1', price='500.00')
    make_order(company, {part.pk: 2}, payment_method='deferred')

    with pytest.raises(CheckoutError) as error:
        make_order(company, {part.pk: 1}, payment_method='deferred')

    assert error.value.messages == ['The order total 450.00 UAH exceeds your free credit limit 100.00 UAH.']
    assert Order.objects.count() == 1
    assert reserved(part) == 2


def test_payments_and_cancellations_free_the_limit(make_order, company, make_part):
    part = make_part('A1', price='500.00')
    paid = make_order(company, {part.pk: 2}, payment_method='deferred')
    CustomerPayment.objects.create(customer=company, order=paid, amount=Decimal('400.00'), method='bank_transfer')
    Order.objects.create(
        customer=company,
        payment_method_id='deferred',
        delivery_method_id='pickup',
        total=Decimal('900.00'),
        status=Order.Status.CANCELLED,
    )
    Order.objects.create(
        customer=company, payment_method_id='online', delivery_method_id='pickup', total=Decimal('900.00')
    )

    assert get_free_credit(company) == Decimal('500.00')
    make_order(company, {part.pk: 1}, payment_method='deferred')


def test_person_cannot_use_deferred_payment(make_order, person, make_part):
    Customer.objects.filter(pk=person.pk).update(credit_limit=Decimal('5000.00'))
    person.refresh_from_db()

    with pytest.raises(CheckoutError) as error:
        make_order(person, {make_part('A1').pk: 1}, payment_method='deferred')

    assert error.value.messages == ['Deferred payment is not available for your account.']


def test_company_without_limit_cannot_use_deferred_payment(make_order, company, make_part):
    Customer.objects.filter(pk=company.pk).update(credit_limit=0)
    company.refresh_from_db()

    with pytest.raises(CheckoutError):
        make_order(company, {make_part('A1').pk: 1}, payment_method='deferred')
