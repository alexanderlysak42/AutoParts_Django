import pytest

from orders.models import CustomerReturn, Order
from purchasing.models import Purchase, SupplierReturn


@pytest.mark.parametrize(
    ('model', 'current', 'target', 'allowed'),
    [
        (Order, Order.Status.NEW, Order.Status.CONFIRMED, True),
        (Order, Order.Status.NEW, Order.Status.SHIPPED, False),
        (Order, Order.Status.ASSEMBLED, Order.Status.CANCELLED, True),
        (Order, Order.Status.SHIPPED, Order.Status.CANCELLED, False),
        (Order, Order.Status.COMPLETED, Order.Status.CANCELLED, False),
        (Order, Order.Status.CANCELLED, Order.Status.NEW, False),
        (Purchase, Purchase.Status.DRAFT, Purchase.Status.PLACED, True),
        (Purchase, Purchase.Status.RECEIVED, Purchase.Status.CANCELLED, False),
        (CustomerReturn, CustomerReturn.Status.REQUESTED, CustomerReturn.Status.REJECTED, True),
        (CustomerReturn, CustomerReturn.Status.REJECTED, CustomerReturn.Status.APPROVED, False),
        (SupplierReturn, SupplierReturn.Status.PLACED, SupplierReturn.Status.SHIPPED, True),
        (SupplierReturn, SupplierReturn.Status.PLACED, SupplierReturn.Status.REFUNDED, False),
    ],
)
def test_can_change_to(model, current, target, allowed):
    assert model(status=current).can_change_to(target) is allowed


@pytest.mark.parametrize('model', [Order, Purchase, CustomerReturn, SupplierReturn])
def test_transitions_use_existing_statuses(model):
    for source, targets in model.STATUS_TRANSITIONS.items():
        assert source in model.Status.values
        assert targets <= set(model.Status.values)
        assert source not in targets
