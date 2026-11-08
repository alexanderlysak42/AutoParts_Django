from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import DecimalField, F, Q, Sum
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel, money_field
from core.validators import normalize_phone, phone_validator

edrpou_validator = RegexValidator(r'^\d{8}$', _('The EDRPOU code must contain 8 digits.'))


class Supplier(models.Model):
    name = models.CharField(_('name'), max_length=255, db_index=True)
    address = models.TextField(_('address'), blank=True)
    phone = models.CharField(_('phone'), max_length=20, blank=True, validators=[phone_validator])
    edrpou = models.CharField(_('EDRPOU'), max_length=8, unique=True, validators=[edrpou_validator])
    is_active = models.BooleanField(pgettext_lazy('supplier', 'active'), default=True)

    class Meta:
        verbose_name = _('supplier')
        verbose_name_plural = _('suppliers')
        ordering = ['name']
        constraints = [
            models.CheckConstraint(condition=Q(edrpou__regex=r'^\d{8}$'), name='purchasing_supplier_edrpou_format'),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        self.phone = normalize_phone(self.phone)


class SupplierOffer(models.Model):
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name='offers', verbose_name=_('supplier'))
    part = models.ForeignKey(
        'catalog.Part', on_delete=models.CASCADE, related_name='supplier_offers', verbose_name=_('part')
    )
    purchase_price = money_field(_('purchase price'))

    class Meta:
        verbose_name = _('supplier offer')
        verbose_name_plural = _('supplier offers')
        ordering = ['part__name', 'purchase_price']
        constraints = [
            models.UniqueConstraint(fields=['supplier', 'part'], name='purchasing_supplieroffer_supplier_part_unique'),
            models.CheckConstraint(condition=Q(purchase_price__gte=0), name='purchasing_supplieroffer_price_gte_0'),
        ]

    def __str__(self):
        return f'{self.supplier}: {self.part} - {self.purchase_price}'


class Purchase(DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel):
    NUMBER_PREFIX = 'ЗК'

    class Status(models.TextChoices):
        DRAFT = 'draft', _('Draft')
        PLACED = 'placed', _('Placed')
        PARTIALLY_RECEIVED = 'partially_received', _('Partially received')
        RECEIVED = 'received', _('Received')
        CANCELLED = 'cancelled', _('Cancelled')

    STATUS_TRANSITIONS = {
        Status.DRAFT: {Status.PLACED, Status.CANCELLED},
        Status.PLACED: {Status.PARTIALLY_RECEIVED, Status.RECEIVED, Status.CANCELLED},
        Status.PARTIALLY_RECEIVED: {Status.RECEIVED},
    }

    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name='purchases', verbose_name=_('supplier')
    )
    purchase_date = models.DateField(_('purchase date'), default=timezone.localdate, db_index=True)
    status = models.CharField(_('status'), max_length=20, choices=Status, default=Status.DRAFT, db_index=True)
    total = money_field(_('total'), default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_purchases',
        verbose_name=_('created by'),
    )

    class Meta:
        verbose_name = _('purchase')
        verbose_name_plural = _('purchases')
        ordering = ['-purchase_date', '-id']
        constraints = [
            models.CheckConstraint(condition=Q(total__gte=0), name='purchasing_purchase_total_gte_0'),
        ]

    def __str__(self):
        return _('%(number)s of %(date)s') % {
            'number': self.number,
            'date': date_format(self.purchase_date, 'SHORT_DATE_FORMAT'),
        }

    def recalculate_total(self):
        total = self.items.aggregate(
            total=Sum(
                F('quantity_ordered') * F('purchase_price'), output_field=DecimalField(max_digits=12, decimal_places=2)
            )
        )['total']
        self.total = total or 0
        self.save(update_fields=['total', 'updated_at'])


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name='items', verbose_name=_('purchase'))
    part = models.ForeignKey(
        'catalog.Part', on_delete=models.PROTECT, related_name='purchase_items', verbose_name=_('part')
    )
    quantity_ordered = models.PositiveIntegerField(_('quantity ordered'))
    quantity_received = models.PositiveIntegerField(_('quantity received'), default=0)
    purchase_price = money_field(_('purchase price'))

    class Meta:
        verbose_name = _('purchase item')
        verbose_name_plural = _('purchase items')
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['purchase', 'part'], name='purchasing_purchaseitem_purchase_part_unique'),
            models.CheckConstraint(
                condition=Q(quantity_ordered__gt=0), name='purchasing_purchaseitem_quantity_ordered_gt_0'
            ),
            models.CheckConstraint(
                condition=Q(quantity_received__lte=F('quantity_ordered')),
                name='purchasing_purchaseitem_received_lte_ordered',
            ),
            models.CheckConstraint(condition=Q(purchase_price__gte=0), name='purchasing_purchaseitem_price_gte_0'),
        ]

    def __str__(self):
        return f'{self.part} × {self.quantity_ordered}'

    @property
    def line_total(self):
        if self.purchase_price is None or self.quantity_ordered is None:
            return None
        return self.purchase_price * self.quantity_ordered


class SupplierReturn(DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel):
    NUMBER_PREFIX = 'ВП'

    class Status(models.TextChoices):
        PLACED = 'placed', _('Placed')
        SHIPPED = 'shipped', _('Shipped')
        REFUNDED = 'refunded', _('Refund received')

    STATUS_TRANSITIONS = {
        Status.PLACED: {Status.SHIPPED},
        Status.SHIPPED: {Status.REFUNDED},
    }

    purchase_item = models.ForeignKey(
        PurchaseItem, on_delete=models.PROTECT, related_name='supplier_returns', verbose_name=_('purchase item')
    )
    quantity = models.PositiveIntegerField(_('quantity'))
    return_date = models.DateField(_('return date'), default=timezone.localdate)
    reason = models.ForeignKey(
        'references.ReturnReason',
        on_delete=models.PROTECT,
        to_field='code',
        db_column='reason',
        related_name='supplier_returns',
        verbose_name=_('reason'),
    )
    amount = money_field(_('amount'))
    status = models.CharField(_('status'), max_length=20, choices=Status, default=Status.PLACED)

    class Meta:
        verbose_name = _('supplier return')
        verbose_name_plural = _('supplier returns')
        ordering = ['-return_date', '-id']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='purchasing_supplierreturn_quantity_gt_0'),
            models.CheckConstraint(condition=Q(amount__gte=0), name='purchasing_supplierreturn_amount_gte_0'),
        ]

    def __str__(self):
        return f'{self.number}: {self.purchase_item.part} × {self.quantity}'
