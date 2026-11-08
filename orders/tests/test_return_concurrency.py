import pytest

from core.testing import return_lines, ship
from orders.models import CustomerReturn
from orders.services import ReturnRequestError, create_return_request

from .test_concurrency import run_concurrently

pytestmark = pytest.mark.django_db(transaction=True)


def test_last_piece_is_returned_once(make_order, company, make_part, manager):
    order = ship(make_order(company, {make_part('A1').pk: 1}), manager)
    item = order.items.get()

    def request():
        return create_return_request(company, order, return_lines({item.pk: (1, 'defect')}))

    results = run_concurrently(request, request)

    created = [result for result in results if isinstance(result, list)]
    errors = [result for result in results if isinstance(result, ReturnRequestError)]
    assert len(created) == 1, results
    assert len(errors) == 1, results
    assert 'at most 0 pcs.' in errors[0].messages[0]
    assert CustomerReturn.objects.count() == 1
