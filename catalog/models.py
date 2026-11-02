from django.db import models

from django.utils.translation import gettext_lazy as _


class Part(models.Model):
    name = models.CharField(_('name'), max_length=255)
    sku = models.CharField(_('SKU'), max_length=50, unique=True)
    price = models.DecimalField(_('price'), max_digits=10, decimal_places=2)

    class Meta:
        verbose_name = _('Part')
        verbose_name_plural = _('Parts')

    def __str__(self):
        return f'{self.sku} {self.name}'
