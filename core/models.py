from django.db import models
from django.utils.translation import gettext_lazy as _


def money_field(verbose_name, **kwargs):
    return models.DecimalField(verbose_name, max_digits=12, decimal_places=2, **kwargs)


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        abstract = True


class StatusTransitionMixin:
    STATUS_TRANSITIONS = {}
    status: str

    def can_change_to(self, status):
        return status in self.STATUS_TRANSITIONS.get(self.status, ())

    @property
    def is_status_final(self):
        return not self.STATUS_TRANSITIONS.get(self.status)


class DocumentNumberMixin(models.Model):
    NUMBER_PREFIX = ''

    class Meta:
        abstract = True

    def get_number(self):
        return f'{self.NUMBER_PREFIX}-{self.pk:06d}' if self.pk else ''

    get_number.short_description = _('number')
    number = property(get_number)
