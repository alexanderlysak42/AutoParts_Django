from django.conf import settings
from django.db import models
from django.db.models import DecimalField, F, Q, Sum
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy as _

from core.models import DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel, money_field
from core.validators import phone_validator
from references.models import OrderStatus


def status_info(code):
    return OrderStatus.get_map().get(code)


class Order(DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel):
    NUMBER_PREFIX = 'З'

    class Status(models.TextChoices):
        NEW = 'new', _('New')
        AWAITING_PAYMENT = 'awaiting_payment', _('Awaiting payment')
        PAID = 'paid', _('Paid')
        CONFIRMED = 'confirmed', _('Confirmed')
        ASSEMBLED = 'assembled', _('Assembled')
        SHIPPED = 'shipped', _('Shipped')
        COMPLETED = 'completed', _('Completed')
        CANCELLED = 'cancelled', _('Cancelled')

    STATUS_TRANSITIONS = {
        Status.NEW: {Status.AWAITING_PAYMENT, Status.CONFIRMED, Status.CANCELLED},
        Status.AWAITING_PAYMENT: {Status.PAID, Status.CANCELLED},
        Status.PAID: {Status.CONFIRMED, Status.CANCELLED},
        Status.CONFIRMED: {Status.ASSEMBLED, Status.CANCELLED},
        Status.ASSEMBLED: {Status.SHIPPED, Status.CANCELLED},
        Status.SHIPPED: {Status.COMPLETED},
    }
    SHIPPED_STATUSES = (Status.SHIPPED, Status.COMPLETED)
    STATUS_BADGES = {
        Status.NEW: 'primary',
        Status.AWAITING_PAYMENT: 'warning',
        Status.PAID: 'info',
        Status.CONFIRMED: 'info',
        Status.ASSEMBLED: 'info',
        Status.SHIPPED: 'primary',
        Status.COMPLETED: 'success',
        Status.CANCELLED: 'secondary',
    }

    customer = models.ForeignKey(
        'customers.Customer', on_delete=models.PROTECT, related_name='orders', verbose_name=_('customer')
    )
    ordered_at = models.DateTimeField(_('ordered at'), default=timezone.now, db_index=True)
    status = models.CharField(_('status'), max_length=20, choices=Status, default=Status.NEW, db_index=True)
    payment_method = models.ForeignKey(
        'references.PaymentMethod',
        on_delete=models.PROTECT,
        to_field='code',
        db_column='payment_method',
        related_name='orders',
        verbose_name=_('payment method'),
    )
    delivery_method = models.ForeignKey(
        'references.DeliveryMethod',
        on_delete=models.PROTECT,
        to_field='code',
        db_column='delivery_method',
        related_name='orders',
        verbose_name=_('delivery method'),
    )
    delivery_address = models.TextField(_('delivery address'), blank=True)
    delivery_city = models.CharField(_('delivery city'), max_length=255, blank=True)
    delivery_city_ref = models.CharField(_('delivery city ID'), max_length=36, blank=True)
    delivery_warehouse = models.CharField(_('delivery branch'), max_length=255, blank=True)
    delivery_warehouse_ref = models.CharField(_('delivery branch ID'), max_length=36, blank=True)
    delivery_cost = money_field(_('delivery cost'), default=0)
    waybill_number = models.CharField(_('waybill number'), max_length=50, blank=True)
    waybill_ref = models.CharField(_('waybill ID'), max_length=36, blank=True)
    shipped_at = models.DateTimeField(_('shipped at'), null=True, blank=True)
    total = money_field(_('total'), default=0)
    contact_phone = models.CharField(_('contact phone'), max_length=20, blank=True, validators=[phone_validator])
    comment = models.TextField(_('comment'), blank=True)
    cancel_reason = models.TextField(_('cancellation reason'), blank=True)

    class Meta:
        verbose_name = _('order')
        verbose_name_plural = _('orders')
        ordering = ['-ordered_at', '-id']
        permissions = [('ship_order', _('Can assemble and ship orders'))]
        indexes = [
            models.Index(fields=['customer', '-ordered_at'], name='orders_order_customer_date_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(delivery_cost__gte=0), name='orders_order_delivery_cost_gte_0'),
            models.CheckConstraint(condition=Q(total__gte=0), name='orders_order_total_gte_0'),
            models.CheckConstraint(
                condition=Q(status__in=['shipped', 'completed'], shipped_at__isnull=False)
                | (~Q(status__in=['shipped', 'completed']) & Q(shipped_at__isnull=True)),
                name='orders_order_shipped_at_matches_status',
            ),
        ]

    def __str__(self):
        return _('%(number)s of %(date)s') % {
            'number': self.number,
            'date': date_format(timezone.localtime(self.ordered_at), 'SHORT_DATE_FORMAT'),
        }

    @property
    def status_label(self):
        info = status_info(self.status)
        return info.label if info else self.get_status_display()

    @property
    def status_badge(self):
        info = status_info(self.status)
        return info.badge if info else self.STATUS_BADGES.get(self.status, 'secondary')

    @property
    def status_description(self):
        info = status_info(self.status)
        return info.client_description if info else ''

    @property
    def tracking_url(self):
        if not self.waybill_number:
            return ''
        return settings.TRACKING_URL.format(number=self.waybill_number)

    def recalculate_total(self):
        items_total = self.items.aggregate(
            total=Sum(F('quantity') * F('sale_price'), output_field=DecimalField(max_digits=12, decimal_places=2))
        )['total']
        self.total = (items_total or 0) + self.delivery_cost
        self.save(update_fields=['total', 'updated_at'])


class OrderStatusChange(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_changes', verbose_name=_('order'))
    status = models.CharField(_('status'), max_length=20, choices=Order.Status)
    changed_at = models.DateTimeField(_('changed at'), default=timezone.now)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        verbose_name=_('changed by'),
    )
    comment = models.TextField(_('comment'), blank=True)

    class Meta:
        verbose_name = _('order status change')
        verbose_name_plural = _('order status history')
        ordering = ['changed_at', 'id']
        indexes = [
            models.Index(fields=['order', 'changed_at'], name='orders_status_order_date_idx'),
        ]

    def __str__(self):
        return f'{self.order.number}: {self.get_status_display()}'

    @property
    def status_label(self):
        info = status_info(self.status)
        return info.label if info else self.get_status_display()

    @property
    def status_badge(self):
        info = status_info(self.status)
        return info.badge if info else Order.STATUS_BADGES.get(self.status, 'secondary')


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items', verbose_name=_('order'))
    part = models.ForeignKey(
        'catalog.Part', on_delete=models.PROTECT, related_name='order_items', verbose_name=_('part')
    )
    quantity = models.PositiveIntegerField(_('quantity'))
    sale_price = money_field(_('sale price'))
    unit_cost = money_field(_('unit cost'), null=True, blank=True)

    class Meta:
        verbose_name = _('order item')
        verbose_name_plural = _('order items')
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['order', 'part'], name='orders_orderitem_order_part_unique'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='orders_orderitem_quantity_gt_0'),
            models.CheckConstraint(condition=Q(sale_price__gte=0), name='orders_orderitem_sale_price_gte_0'),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name='orders_orderitem_unit_cost_gte_0'),
        ]

    def __str__(self):
        return f'{self.part} × {self.quantity}'

    @property
    def line_total(self):
        if self.sale_price is None or self.quantity is None:
            return None
        return self.sale_price * self.quantity


class CustomerReturn(DocumentNumberMixin, StatusTransitionMixin, TimeStampedModel):
    NUMBER_PREFIX = 'В'

    class Status(models.TextChoices):
        REQUESTED = 'requested', _('Requested')
        APPROVED = 'approved', _('Approved')
        REJECTED = 'rejected', _('Rejected')
        RECEIVED = 'received', _('Received at warehouse')
        REFUNDED = 'refunded', _('Refunded')

    STATUS_TRANSITIONS = {
        Status.REQUESTED: {Status.APPROVED, Status.REJECTED},
        Status.APPROVED: {Status.RECEIVED},
        Status.RECEIVED: {Status.REFUNDED},
    }
    STATUS_BADGES = {
        Status.REQUESTED: 'warning',
        Status.APPROVED: 'info',
        Status.REJECTED: 'secondary',
        Status.RECEIVED: 'info',
        Status.REFUNDED: 'success',
    }

    order_item = models.ForeignKey(
        OrderItem, on_delete=models.PROTECT, related_name='returns', verbose_name=_('order item')
    )
    quantity = models.PositiveIntegerField(_('quantity'))
    return_date = models.DateField(_('return date'), default=timezone.localdate)
    reason = models.ForeignKey(
        'references.ReturnReason',
        on_delete=models.PROTECT,
        to_field='code',
        db_column='reason',
        related_name='customer_returns',
        verbose_name=_('reason'),
    )
    refund_amount = money_field(_('refund amount'))
    status = models.CharField(_('status'), max_length=20, choices=Status, default=Status.REQUESTED)
    is_defective = models.BooleanField(_('defective'), default=False)
    comment = models.TextField(_('customer comment'), blank=True)
    manager_comment = models.TextField(_('manager comment'), blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        verbose_name=_('reviewed by'),
    )
    reviewed_at = models.DateTimeField(_('reviewed at'), null=True, blank=True)

    class Meta:
        verbose_name = _('customer return')
        verbose_name_plural = _('customer returns')
        ordering = ['-return_date', '-id']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='orders_customerreturn_quantity_gt_0'),
            models.CheckConstraint(condition=Q(refund_amount__gte=0), name='orders_customerreturn_refund_gte_0'),
            models.CheckConstraint(
                condition=Q(status='requested', reviewed_at__isnull=True)
                | (~Q(status='requested') & Q(reviewed_at__isnull=False)),
                name='orders_customerreturn_reviewed_matches_status',
            ),
        ]

    def __str__(self):
        return f'{self.number}: {self.order_item.part} × {self.quantity}'

    @property
    def status_badge(self):
        return self.STATUS_BADGES.get(self.status, 'secondary')


class Cart(TimeStampedModel):
    MAX_QUANTITY = 999

    customer = models.OneToOneField(
        'customers.Customer', on_delete=models.CASCADE, related_name='cart', verbose_name=_('customer')
    )

    class Meta:
        verbose_name = _('cart')
        verbose_name_plural = _('carts')

    def __str__(self):
        return str(self.customer)


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items', verbose_name=_('cart'))
    part = models.ForeignKey('catalog.Part', on_delete=models.CASCADE, related_name='+', verbose_name=_('part'))
    quantity = models.PositiveIntegerField(_('quantity'))

    class Meta:
        verbose_name = _('cart item')
        verbose_name_plural = _('cart items')
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['cart', 'part'], name='orders_cartitem_cart_part_unique'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='orders_cartitem_quantity_gt_0'),
        ]

    def __str__(self):
        return f'{self.part} × {self.quantity}'
