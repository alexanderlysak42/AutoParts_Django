from django.db import models
from django.utils.translation import gettext_lazy as _


class FinancialReport(models.Model):
    class Meta:
        managed = False
        default_permissions = ('view',)
        verbose_name = _('financial report')
        verbose_name_plural = _('financial reports')

    def __str__(self):
        return str(self._meta.verbose_name)
