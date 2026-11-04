from dataclasses import dataclass
from decimal import Decimal

from catalog.models import Part
from customers.selectors import get_request_customer
from pricing.services import annotate_sale_price

from .models import Cart as CartModel
from .models import CartItem

SESSION_KEY = 'cart'


@dataclass
class CartLine:
    part: Part
    quantity: int

    @property
    def price(self):
        return self.part.sale_price

    @property
    def line_total(self):
        return self.part.sale_price * self.quantity

    @property
    def available(self):
        return self.part.available_quantity

    @property
    def is_short(self):
        return self.quantity > self.available


class Cart:
    def __init__(self, request, customer=None):
        self.session = request.session
        self.customer = customer if customer is not None else get_request_customer(request)

    def items(self):
        if self.customer is not None:
            return dict(CartItem.objects.filter(cart__customer=self.customer).values_list('part_id', 'quantity'))
        return {int(part_id): quantity for part_id, quantity in self.session.get(SESSION_KEY, {}).items()}

    def set_quantity(self, part_id, quantity):
        quantity = max(0, min(int(quantity), CartModel.MAX_QUANTITY))
        if self.customer is not None:
            if quantity == 0:
                CartItem.objects.filter(cart__customer=self.customer, part_id=part_id).delete()
                return
            cart, _created = CartModel.objects.get_or_create(customer=self.customer)
            CartItem.objects.update_or_create(cart=cart, part_id=part_id, defaults={'quantity': quantity})
            return
        items = self.session.get(SESSION_KEY, {})
        if quantity == 0:
            items.pop(str(part_id), None)
        else:
            items[str(part_id)] = quantity
        self.session[SESSION_KEY] = items
        self.session.modified = True

    def add(self, part_id, quantity=1):
        self.set_quantity(part_id, self.items().get(part_id, 0) + quantity)

    def remove(self, part_id):
        self.set_quantity(part_id, 0)

    def clear(self):
        if self.customer is not None:
            CartItem.objects.filter(cart__customer=self.customer).delete()
        else:
            self.session.pop(SESSION_KEY, None)

    def remove_inactive(self):
        items = self.items()
        inactive = list(Part.objects.filter(pk__in=items, is_active=False).order_by('name'))
        missing = set(items) - set(Part.objects.filter(pk__in=items).values_list('pk', flat=True))
        for part_id in missing | {part.pk for part in inactive}:
            self.remove(part_id)
        return inactive

    def lines(self):
        items = self.items()
        parts = annotate_sale_price(
            Part.objects.filter(pk__in=items, is_active=True).select_related('stock'), self.customer
        ).order_by('name', 'pk')
        return [CartLine(part, items[part.pk]) for part in parts]

    @property
    def count(self):
        return sum(self.items().values())

    @staticmethod
    def total(lines):
        return sum((line.line_total for line in lines), Decimal('0.00'))


def merge_session_cart(sender, request, user, **kwargs):
    items = request.session.pop(SESSION_KEY, None)
    if not items:
        return
    customer = get_request_customer(request)
    if customer is None:
        request.session[SESSION_KEY] = items
        return
    cart = Cart(request, customer)
    current = cart.items()
    for part_id, quantity in items.items():
        part_id = int(part_id)
        cart.set_quantity(part_id, current.get(part_id, 0) + quantity)
