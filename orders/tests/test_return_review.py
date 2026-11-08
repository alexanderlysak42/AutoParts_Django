import pytest
from django.urls import reverse

from core.testing import return_lines, ship
from orders.models import CustomerReturn
from orders.selectors import returnable_items
from orders.services import ReturnReviewError, create_return_request, review_return

pytestmark = pytest.mark.django_db


@pytest.fixture
def request_return(make_order, company, make_part, manager):
    order = ship(make_order(company, {make_part('A1').pk: 2}), manager)
    item = order.items.get()
    return create_return_request(company, order, return_lines({item.pk: (2, 'defect')}))[0]


def test_approve(request_return, manager, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        review_return(request_return, True, manager)

    request_return.refresh_from_db()
    assert request_return.status == CustomerReturn.Status.APPROVED
    assert (request_return.reviewed_by, request_return.reviewed_at is not None) == (manager, True)
    assert 'approved' in mailoutbox[0].subject


def test_reject_needs_comment(request_return, manager):
    with pytest.raises(ReturnReviewError):
        review_return(request_return, False, manager, ' ')

    request_return.refresh_from_db()
    assert request_return.status == CustomerReturn.Status.REQUESTED


def test_reject_returns_quantity(request_return, manager):
    review_return(request_return, False, manager, 'Installed part')

    request_return.refresh_from_db()
    order = request_return.order_item.order
    assert request_return.manager_comment == 'Installed part'
    assert [item.returnable for item in returnable_items(order)] == [2]


def test_cannot_review_twice(request_return, manager):
    review_return(request_return, True, manager)

    with pytest.raises(ReturnReviewError):
        review_return(request_return, False, manager, 'Changed mind')


def test_customer_sees_manager_comment(request_return, manager, company_client):
    review_return(request_return, False, manager, 'Installed part')

    response = company_client.get(reverse('cabinet_returns'))

    assert 'Installed part' in response.content.decode()


def test_admin_reject_page(admin_client, request_return):
    url = reverse('admin:orders_customerreturn_changelist')

    response = admin_client.post(
        url,
        {'action': 'mark_rejected', '_selected_action': [request_return.pk], 'apply': '1', 'comment': 'No receipt'},
    )

    assert response.status_code == 302
    request_return.refresh_from_db()
    assert request_return.status == CustomerReturn.Status.REJECTED
