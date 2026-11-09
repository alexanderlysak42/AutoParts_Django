from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.models import DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel, money_field


class CustomerPayment(DocumentNumberMixin, TimeStampedModel):
    NUMBER_PREFIX = 'ПК'

    class Method(models.TextChoices):
        CARD = 'card', _('Online by card')
        CASH = 'cash', _('Cash on delivery')
        BANK_TRANSFER = 'bank_transfer', _('Bank transfer')

    customer = models.ForeignKey(
        'customers.Customer', on_delete=models.PROTECT, related_name='payments', verbose_name=_('customer')
    )
    order = models.ForeignKey(
        'orders.Order',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='payments',
        verbose_name=_('order'),
    )
    paid_on = models.DateField(_('payment date'), default=timezone.localdate, db_index=True)
    amount = money_field(_('amount'))
    method = models.CharField(_('payment method'), max_length=20, choices=Method)
    external_transaction_id = models.CharField(_('external transaction ID'), max_length=100, blank=True)

    class Meta:
        verbose_name = _('customer payment')
        verbose_name_plural = _('customer payments')
        ordering = ['-paid_on', '-id']
        indexes = [
            models.Index(fields=['customer', '-paid_on'], name='finance_pay_customer_date_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='finance_customerpayment_amount_gt_0'),
            models.UniqueConstraint(
                fields=['external_transaction_id'],
                condition=~Q(external_transaction_id=''),
                name='finance_customerpayment_transaction_unique',
            ),
        ]

    def __str__(self):
        return f'{self.number}: {self.customer} - {self.amount} ({self.paid_on})'


class SupplierPayment(DocumentNumberMixin, TimeStampedModel):
    NUMBER_PREFIX = 'ОП'

    supplier = models.ForeignKey(
        'purchasing.Supplier', on_delete=models.PROTECT, related_name='payments', verbose_name=_('supplier')
    )
    purchase = models.ForeignKey(
        'purchasing.Purchase', on_delete=models.PROTECT, related_name='payments', verbose_name=_('purchase')
    )
    paid_on = models.DateField(_('payment date'), default=timezone.localdate, db_index=True)
    amount = money_field(_('amount'))
    method = models.CharField(
        _('payment method'), max_length=20, choices=CustomerPayment.Method, default=CustomerPayment.Method.BANK_TRANSFER
    )

    class Meta:
        verbose_name = _('supplier payment')
        verbose_name_plural = _('supplier payments')
        ordering = ['-paid_on', '-id']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='finance_supplierpayment_amount_gt_0'),
        ]

    def __str__(self):
        return f'{self.number}: {self.supplier} - {self.amount} ({self.paid_on})'


class CustomerRefund(DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel):
    NUMBER_PREFIX = 'ВК'

    class Status(models.TextChoices):
        PENDING = 'pending', _('Awaiting payout')
        PAID = 'paid', _('Paid out')

    STATUS_TRANSITIONS = {Status.PENDING: {Status.PAID}}
    STATUS_BADGES = {
        Status.PENDING: 'warning',
        Status.PAID: 'success',
    }

    customer = models.ForeignKey(
        'customers.Customer', on_delete=models.PROTECT, related_name='refunds', verbose_name=_('customer')
    )
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT, related_name='refunds', verbose_name=_('order'))
    amount = money_field(_('amount'))
    reason = models.TextField(_('reason'))
    status = models.CharField(_('status'), max_length=20, choices=Status, default=Status.PENDING, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        verbose_name=_('created by'),
    )
    paid_on = models.DateField(_('payout date'), null=True, blank=True)

    class Meta:
        verbose_name = _('customer refund')
        verbose_name_plural = _('customer refunds')
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['customer', '-created_at'], name='finance_refund_cust_date_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='finance_customerrefund_amount_gt_0'),
            models.CheckConstraint(
                condition=Q(status='paid', paid_on__isnull=False) | (~Q(status='paid') & Q(paid_on__isnull=True)),
                name='finance_customerrefund_paid_on_matches_status',
            ),
        ]

    def __str__(self):
        return f'{self.number}: {self.amount}'

    @property
    def status_badge(self):
        return self.STATUS_BADGES.get(self.status, 'secondary')
