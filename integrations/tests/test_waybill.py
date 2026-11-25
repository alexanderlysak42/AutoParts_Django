import io
import json
from unittest import mock

import pytest
from django.test import override_settings
from django.urls import reverse

from accounts.roles import WAREHOUSE_KEEPER
from core.testing import make_staff
from integrations import delivery
from integrations.services import WaybillError, create_waybill
from orders.models import Order
from orders.services import StatusChangeError, change_order_status

pytestmark = pytest.mark.django_db

DEMO = override_settings(DELIVERY_PROVIDER='integrations.delivery.DemoDeliveryProvider')
NP = override_settings(
    DELIVERY_PROVIDER='integrations.delivery.NovaPoshtaProvider',
    NOVA_POSHTA_API_KEY='key',
    NOVA_POSHTA_SENDER_CITY_REF='sender-city',
    NOVA_POSHTA_SENDER_REF='sender',
    NOVA_POSHTA_SENDER_CONTACT_REF='sender-contact',
    NOVA_POSHTA_SENDER_ADDRESS_REF='sender-branch',
    NOVA_POSHTA_SENDER_PHONE='+380671112233',
)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def responses(*payloads):
    return mock.patch(
        'integrations.delivery.urllib.request.urlopen',
        side_effect=[FakeResponse(json.dumps(payload).encode()) for payload in payloads],
    )


def sent(urlopen, index):
    return json.loads(urlopen.call_args_list[index].args[0].data)


@pytest.fixture
def courier_order(person, make_part, make_order, manager):
    person.user.last_name = 'Шевченко'
    person.user.first_name = 'Тарас'
    person.user.save()
    with override_settings(DELIVERY_PROVIDER='integrations.delivery.FlatRateProvider'):
        order = make_order(person, {make_part('WB-1').pk: 2}, delivery_method='courier', delivery_address='Kyiv')
    Order.objects.filter(pk=order.pk).update(
        delivery_city='м. Київ',
        delivery_city_ref='demo-kyiv',
        delivery_warehouse='Відділення №1',
        delivery_warehouse_ref='demo-kyiv-1',
    )
    change_order_status(order, Order.Status.CONFIRMED, manager)
    change_order_status(order, Order.Status.ASSEMBLED, manager)
    order.refresh_from_db()
    return order


@DEMO
def test_demo_waybill_is_saved(courier_order, manager):
    order = create_waybill(courier_order, manager)

    assert order.waybill_number == str(20450000000000 + order.pk)
    assert order.waybill_ref == f'demo-{order.pk}'
    assert order.tracking_url.endswith(order.waybill_number)


@DEMO
def test_shipping_requires_waybill(courier_order, manager):
    with pytest.raises(StatusChangeError):
        change_order_status(courier_order, Order.Status.SHIPPED, manager)

    create_waybill(courier_order, manager)
    order = change_order_status(courier_order, Order.Status.SHIPPED, manager)

    assert order.status == Order.Status.SHIPPED


@DEMO
def test_second_waybill_is_rejected(courier_order, manager):
    create_waybill(courier_order, manager)

    with pytest.raises(WaybillError):
        create_waybill(courier_order, manager)


@DEMO
def test_not_assembled_order_is_rejected(person, make_part, make_order, manager):
    order = make_order(person, {make_part('WB-2').pk: 1})

    with pytest.raises(WaybillError):
        create_waybill(order, manager)


@override_settings(DELIVERY_PROVIDER='integrations.delivery.FlatRateProvider')
def test_flat_rate_does_not_create_waybills(courier_order, manager):
    with pytest.raises(WaybillError):
        create_waybill(courier_order, manager)

    order = change_order_status(courier_order, Order.Status.SHIPPED, manager)

    assert order.status == Order.Status.SHIPPED


@NP
def test_nova_poshta_waybill_request(courier_order, manager):
    recipient = {'success': True, 'data': [{'Ref': 'rec', 'ContactPerson': {'data': [{'Ref': 'rec-contact'}]}}]}
    document = {'success': True, 'data': [{'Ref': 'doc-ref', 'IntDocNumber': '20450123456789', 'CostOnSite': 70}]}

    with responses(recipient, document) as urlopen:
        order = create_waybill(courier_order, manager)

    assert (order.waybill_number, order.waybill_ref) == ('20450123456789', 'doc-ref')
    person = sent(urlopen, 0)
    assert person['calledMethod'] == 'save'
    assert person['methodProperties']['LastName'] == 'Шевченко'
    assert person['methodProperties']['Phone'] == '380501234567'
    properties = sent(urlopen, 1)['methodProperties']
    assert properties['Sender'] == 'sender'
    assert properties['SendersPhone'] == '380671112233'
    assert properties['Recipient'] == 'rec'
    assert properties['ContactRecipient'] == 'rec-contact'
    assert properties['CityRecipient'] == 'demo-kyiv'
    assert properties['RecipientAddress'] == 'demo-kyiv-1'
    assert properties['Weight'] == '2.000'
    assert properties['AfterpaymentOnGoodsCost'] == delivery.whole(courier_order.total)


@NP
def test_nova_poshta_error_keeps_order_without_waybill(courier_order, manager):
    with responses({'success': False, 'errors': ['RecipientsPhone is invalid'], 'data': []}):
        with pytest.raises(WaybillError) as error:
            create_waybill(courier_order, manager)

    assert 'RecipientsPhone is invalid' in str(error.value)
    courier_order.refresh_from_db()
    assert courier_order.waybill_number == ''


@NP
@override_settings(NOVA_POSHTA_SENDER_REF='')
def test_missing_sender_settings(courier_order, manager):
    with pytest.raises(WaybillError) as error:
        create_waybill(courier_order, manager)

    assert 'sender' in str(error.value)


def test_company_recipient_needs_full_name(company):
    with pytest.raises(delivery.DeliveryError):
        delivery.recipient_name(company)

    company.contact_person = 'Коваль Петро Іванович'

    assert delivery.recipient_name(company) == ('Коваль', 'Петро', 'Іванович')


@DEMO
def test_admin_action_creates_waybill(client, courier_order):
    client.force_login(make_staff(WAREHOUSE_KEEPER))

    response = client.post(
        reverse('admin:orders_order_changelist'),
        {'action': 'create_waybills', '_selected_action': [courier_order.pk]},
    )

    assert response.status_code == 302
    courier_order.refresh_from_db()
    assert courier_order.waybill_number
