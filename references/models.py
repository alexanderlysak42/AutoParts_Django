from django.core.cache import cache
from django.db import models
from django.utils.translation import get_language, pgettext_lazy
from django.utils.translation import gettext_lazy as _

from core.choices import Badge, DeliveryKind, PaymentKind

ORDER_STATUSES_CACHE_KEY = 'references:order_statuses'
ORDER_STATUSES_CACHE_TIMEOUT = 60


class NamedReference(models.Model):
    code = models.SlugField(_('code'), max_length=20, unique=True)
    name_uk = models.CharField(_('name (Ukrainian)'), max_length=100)
    name_en = models.CharField(_('name (English)'), max_length=100, blank=True)
    name_ru = models.CharField(_('name (Russian)'), max_length=100, blank=True)
    sort_order = models.PositiveSmallIntegerField(_('sort order'), default=0)

    class Meta:
        abstract = True
        ordering = ['sort_order', 'code']

    def __str__(self):
        return self.label

    @property
    def label(self):
        language = (get_language() or 'uk')[:2]
        return getattr(self, f'name_{language}', '') or self.name_uk


class Reference(NamedReference):
    is_active = models.BooleanField(pgettext_lazy('reference', 'active'), default=True)

    class Meta(NamedReference.Meta):
        abstract = True


class PaymentMethod(Reference):
    kind = models.CharField(_('kind'), max_length=20, choices=PaymentKind)
    description = models.TextField(_('description for customer'), blank=True)

    class Meta(Reference.Meta):
        verbose_name = _('payment method')
        verbose_name_plural = _('payment methods')


class DeliveryMethod(Reference):
    kind = models.CharField(_('kind'), max_length=20, choices=DeliveryKind)
    description = models.TextField(_('description for customer'), blank=True)

    class Meta(Reference.Meta):
        verbose_name = _('delivery method')
        verbose_name_plural = _('delivery methods')


class ReturnReason(Reference):
    class Meta(Reference.Meta):
        verbose_name = _('return reason')
        verbose_name_plural = _('return reasons')


class OrderStatus(NamedReference):
    badge = models.CharField(_('badge colour'), max_length=20, choices=Badge, default=Badge.SECONDARY)
    client_description = models.TextField(_('description for customer'), blank=True)

    class Meta(NamedReference.Meta):
        verbose_name = _('order status')
        verbose_name_plural = _('order statuses')

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        cache.delete(ORDER_STATUSES_CACHE_KEY)

    @classmethod
    def get_map(cls):
        statuses = cache.get(ORDER_STATUSES_CACHE_KEY)
        if statuses is None:
            statuses = {status.code: status for status in cls.objects.all()}
            cache.set(ORDER_STATUSES_CACHE_KEY, statuses, ORDER_STATUSES_CACHE_TIMEOUT)
        return statuses
