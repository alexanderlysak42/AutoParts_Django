from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import money_field

LOW_STOCK_THRESHOLD = 5


class Part(models.Model):
    sku = models.CharField(_('SKU'), max_length=50, unique=True)
    sku_normalized = models.CharField(_('normalized SKU'), max_length=50, db_index=True, editable=False)
    name = models.CharField(_('name'), max_length=255, db_index=True)
    manufacturer = models.CharField(_('manufacturer'), max_length=100, db_index=True)
    retail_price = money_field(_('retail price'))
    weight_kg = models.DecimalField(
        _('weight, kg'), max_digits=7, decimal_places=3, default=settings.DEFAULT_PART_WEIGHT_KG
    )
    note = models.TextField(_('note'), blank=True)
    is_active = models.BooleanField(pgettext_lazy('part', 'active'), default=True)

    class Meta:
        verbose_name = _('Part')
        verbose_name_plural = _('Parts')
        ordering = ['name']
        indexes = [
            GinIndex(SearchVector('name', 'manufacturer', config='simple'), name='catalog_part_search_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(retail_price__gte=0), name='catalog_part_retail_price_gte_0'),
            models.CheckConstraint(condition=Q(weight_kg__gt=0), name='catalog_part_weight_gt_0'),
        ]

    def __str__(self):
        return f'{self.sku} - {self.name}'

    def save(self, *args, **kwargs):
        self.sku_normalized = self.normalize_sku(self.sku)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        if self.slug:
            return reverse('catalog:detail', kwargs={'pk': self.pk, 'slug': self.slug})
        return reverse('catalog:detail', kwargs={'pk': self.pk})

    @property
    def slug(self):
        return slugify(self.sku)

    @property
    def available_quantity(self):
        stock = getattr(self, 'stock', None)
        return stock.available if stock else 0

    @property
    def availability(self):
        quantity = self.available_quantity
        if quantity >= LOW_STOCK_THRESHOLD:
            return 'in_stock'
        if quantity > 0:
            return 'low'
        return 'on_order'

    @staticmethod
    def normalize_sku(sku):
        return ''.join(ch for ch in sku if ch.isalnum()).upper()
