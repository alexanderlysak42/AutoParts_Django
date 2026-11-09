from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import TimeStampedModel, money_field


class PaymentTransaction(TimeStampedModel):
    class Status(models.TextChoices):
        CREATED = 'created', _('Created')
        PROCESSING = 'processing', _('Processing')
        SUCCESS = 'success', _('Successful')
        FAILURE = 'failure', _('Failed')

    FINAL_STATUSES = (Status.SUCCESS, Status.FAILURE)

    order = models.ForeignKey(
        'orders.Order', on_delete=models.PROTECT, related_name='payment_transactions', verbose_name=_('order')
    )
    provider = models.CharField(_('provider'), max_length=30)
    reference = models.CharField(_('reference'), max_length=64, unique=True)
    amount = money_field(_('amount'))
    status = models.CharField(_('status'), max_length=20, choices=Status, default=Status.CREATED, db_index=True)
    external_id = models.CharField(_('external transaction ID'), max_length=100, blank=True)
    payment = models.OneToOneField(
        'finance.CustomerPayment',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transaction',
        verbose_name=_('payment'),
    )
    error = models.TextField(_('error'), blank=True)
    payload = models.JSONField(_('provider response'), default=dict, blank=True)

    class Meta:
        verbose_name = _('payment transaction')
        verbose_name_plural = _('payment transactions')
        ordering = ['-created_at', '-id']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='integrations_paymenttransaction_amount_gt_0'),
        ]

    def __str__(self):
        return self.reference
