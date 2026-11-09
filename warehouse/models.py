from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Stock(models.Model):
    part = models.OneToOneField('catalog.Part', on_delete=models.PROTECT, related_name='stock', verbose_name=_('part'))
    quantity = models.PositiveIntegerField(_('quantity'), default=0)
    reserved = models.PositiveIntegerField(_('reserved'), default=0)
    min_quantity = models.PositiveIntegerField(_('minimum quantity'), default=0)
    average_cost = models.DecimalField(_('average cost'), max_digits=14, decimal_places=4, default=0)

    class Meta:
        verbose_name = _('stock')
        verbose_name_plural = _('stock')
        ordering = ['part__name']
        constraints = [
            models.CheckConstraint(condition=Q(average_cost__gte=0), name='warehouse_stock_average_cost_gte_0'),
            models.CheckConstraint(
                condition=Q(reserved__lte=F('quantity')), name='warehouse_stock_reserved_lte_quantity'
            ),
        ]

    def __str__(self):
        return f'{self.part}: {self.quantity}'

    @property
    def available(self):
        return self.quantity - self.reserved

    @property
    def is_below_minimum(self):
        return self.quantity < self.min_quantity


class StockMovement(models.Model):
    class Type(models.TextChoices):
        RECEIPT = 'receipt', _('Receipt')
        SHIPMENT = 'shipment', _('Shipment')
        CUSTOMER_RETURN = 'customer_return', _('Customer return')
        SUPPLIER_RETURN = 'supplier_return', _('Supplier return')
        ADJUSTMENT = 'adjustment', _('Adjustment')

    part = models.ForeignKey(
        'catalog.Part', on_delete=models.PROTECT, related_name='stock_movements', verbose_name=_('part')
    )
    movement_type = models.CharField(_('movement type'), max_length=20, choices=Type)
    quantity = models.IntegerField(_('quantity'))
    moved_at = models.DateTimeField(_('moved at'), default=timezone.now, db_index=True)
    purchase_item = models.ForeignKey(
        'purchasing.PurchaseItem',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='stock_movements',
        verbose_name=_('purchase item'),
    )
    order_item = models.ForeignKey(
        'orders.OrderItem',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='stock_movements',
        verbose_name=_('order item'),
    )
    customer_return = models.ForeignKey(
        'orders.CustomerReturn',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='stock_movements',
        verbose_name=_('customer return'),
    )
    supplier_return = models.ForeignKey(
        'purchasing.SupplierReturn',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='stock_movements',
        verbose_name=_('supplier return'),
    )
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='stock_movements',
        verbose_name=_('performed by'),
    )

    class Meta:
        verbose_name = _('stock movement')
        verbose_name_plural = _('stock movements')
        ordering = ['-moved_at', '-id']
        indexes = [
            models.Index(fields=['part', 'moved_at'], name='warehouse_move_part_date_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity=0), name='warehouse_movement_quantity_not_0'),
            models.CheckConstraint(
                condition=Q(movement_type__in=['receipt', 'customer_return'], quantity__gt=0)
                | Q(movement_type__in=['shipment', 'supplier_return'], quantity__lt=0)
                | Q(movement_type='adjustment'),
                name='warehouse_movement_quantity_sign',
            ),
            models.CheckConstraint(
                condition=Q(
                    movement_type='receipt',
                    purchase_item__isnull=False,
                    order_item__isnull=True,
                    customer_return__isnull=True,
                    supplier_return__isnull=True,
                )
                | Q(
                    movement_type='shipment',
                    purchase_item__isnull=True,
                    order_item__isnull=False,
                    customer_return__isnull=True,
                    supplier_return__isnull=True,
                )
                | Q(
                    movement_type='customer_return',
                    purchase_item__isnull=True,
                    order_item__isnull=True,
                    customer_return__isnull=False,
                    supplier_return__isnull=True,
                )
                | Q(
                    movement_type='supplier_return',
                    purchase_item__isnull=True,
                    order_item__isnull=True,
                    customer_return__isnull=True,
                    supplier_return__isnull=False,
                )
                | Q(
                    movement_type='adjustment',
                    purchase_item__isnull=True,
                    order_item__isnull=True,
                    customer_return__isnull=True,
                    supplier_return__isnull=True,
                ),
                name='warehouse_movement_document_matches_type',
            ),
        ]

    def __str__(self):
        return f'{self.get_movement_type_display()}: {self.part} {self.quantity:+d}'


class LowStockNotification(models.Model):
    part = models.ForeignKey(
        'catalog.Part', on_delete=models.CASCADE, related_name='low_stock_notifications', verbose_name=_('part')
    )
    quantity = models.PositiveIntegerField(_('quantity'))
    min_quantity = models.PositiveIntegerField(_('minimum quantity'))
    created_at = models.DateTimeField(_('created at'), default=timezone.now, db_index=True)
    is_read = models.BooleanField(_('read'), default=False)

    class Meta:
        verbose_name = _('low stock notification')
        verbose_name_plural = _('low stock notifications')
        ordering = ['is_read', '-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['part'], condition=Q(is_read=False), name='warehouse_lowstock_one_unread_per_part'
            ),
        ]

    def __str__(self):
        return f'{self.part}: {self.quantity} / {self.min_quantity}'
