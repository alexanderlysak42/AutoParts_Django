from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import money_field


class PriceGroup(models.Model):
    name = models.CharField(_('name'), max_length=100, unique=True)
    discount_percent = models.DecimalField(_('discount, %'), max_digits=5, decimal_places=2, default=0)

    class Meta:
        verbose_name = _('price group')
        verbose_name_plural = _('price groups')
        ordering = ['name']

        constraints = [
            models.CheckConstraint(
                condition=Q(discount_percent__gte=0, discount_percent__lte=100),
                name='pricing_pricegroup_discount_0_100',
            ),
        ]

    def __str__(self):
        return self.name


class WholesalePrice(models.Model):
    part = models.ForeignKey(
        'catalog.Part', on_delete=models.CASCADE, related_name='wholesale_prices', verbose_name=_('part')
    )
    price_group = models.ForeignKey(
        PriceGroup, on_delete=models.CASCADE, related_name='wholesale_prices', verbose_name=_('price group')
    )
    price = money_field(_('price'))

    class Meta:
        verbose_name = _('wholesale price')
        verbose_name_plural = _('wholesale prices')
        ordering = ['part__name', 'price_group__name']
        constraints = [
            models.UniqueConstraint(fields=['part', 'price_group'], name='pricing_wholesaleprice_part_group_unique'),
            models.CheckConstraint(condition=Q(price__gte=0), name='pricing_wholesaleprice_price_gte_0'),
        ]

    def __str__(self):
        return f'{self.part} / {self.price_group}: {self.price}'
