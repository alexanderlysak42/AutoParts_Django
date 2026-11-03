from decimal import ROUND_HALF_UP, Decimal

from .models import WholesalePrice

CENT = Decimal('0.01')


def get_sale_price(part, customer=None):
    price_group = customer.price_group if customer else None
    if price_group is None:
        return part.retail_price
    wholesale_prices = WholesalePrice.objects.filter(part=part, price_group=price_group)
    wholesale = wholesale_prices.values_list('price', flat=True).first()
    if wholesale is not None:
        return wholesale
    discount = part.retail_price * price_group.discount_percent / 100
    return (part.retail_price - discount).quantize(CENT, rounding=ROUND_HALF_UP)
