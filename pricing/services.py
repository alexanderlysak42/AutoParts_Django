from decimal import ROUND_HALF_UP, Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce, Round

from customers.models import Customer

from .models import WholesalePrice

CENT = Decimal('0.01')
HUNDRED = Decimal(100)
MONEY = DecimalField(max_digits=12, decimal_places=2)


def get_price_group(customer):
    if customer is None or customer.type != Customer.Type.COMPANY:
        return None
    return customer.price_group


def get_sale_price(part, customer=None):
    price_group = get_price_group(customer)
    if price_group is None:
        return part.retail_price
    wholesale_prices = WholesalePrice.objects.filter(part=part, price_group=price_group)
    wholesale = wholesale_prices.values_list('price', flat=True).first()
    if wholesale is not None:
        return wholesale
    price = part.retail_price * (HUNDRED - price_group.discount_percent) / HUNDRED
    return price.quantize(CENT, rounding=ROUND_HALF_UP)


def annotate_sale_price(queryset, customer=None):
    price_group = get_price_group(customer)
    if price_group is None:
        return queryset.annotate(sale_price=F('retail_price'))
    wholesale = WholesalePrice.objects.filter(part=OuterRef('pk'), price_group=price_group).values('price')[:1]
    discounted = ExpressionWrapper(
        F('retail_price') * Value(HUNDRED - price_group.discount_percent) / Value(HUNDRED),
        output_field=DecimalField(max_digits=20, decimal_places=8),
    )
    return queryset.annotate(
        sale_price=Coalesce(Subquery(wholesale, output_field=MONEY), Round(discounted, 2), output_field=MONEY)
    )
