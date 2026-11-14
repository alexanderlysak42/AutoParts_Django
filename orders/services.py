from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.admin.models import CHANGE, LogEntry
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from catalog.models import Part
from core.choices import DeliveryKind, PaymentKind
from core.notifications import notify_customer
from customers.models import Customer
from finance.models import CustomerPayment, CustomerRefund
from finance.services import get_credit_exposure, get_free_credit, get_overdue_orders
from integrations import delivery
from pricing.services import annotate_sale_price
from warehouse.services import WarehouseError, lock_stock, release, reserve, ship_order_items

from .models import CartItem, CustomerReturn, Order, OrderItem, OrderStatusChange


class CheckoutError(Exception):
    def __init__(self, messages):
        super().__init__(messages)
        self.messages = messages


class StatusChangeError(Exception):
    pass


class ReturnReviewError(Exception):
    pass


class ReturnRequestError(Exception):
    def __init__(self, messages):
        super().__init__(messages)
        self.messages = messages


def can_use_deferred_payment(customer):
    return customer.type == Customer.Type.COMPANY and customer.credit_limit > 0


ZERO = Decimal('0.00')


def cart_weight(parts, items):
    return sum(
        (parts[part_id].weight_kg * quantity for part_id, quantity in items.items() if part_id in parts),
        Decimal('0'),
    )


def get_delivery_cost(delivery_method, items_total, weight=Decimal('0'), city_ref=''):
    if delivery_method is None or delivery_method.kind != DeliveryKind.COURIER:
        return ZERO
    if items_total >= settings.FREE_DELIVERY_FROM:
        return ZERO
    if delivery.provider_requires_city() and not city_ref:
        raise delivery.DeliveryError(_('Select a delivery city.'))
    return delivery.quote(city_ref, weight, items_total)


def format_money(value):
    return f'{value:.2f}'


def place_order(
    customer,
    items,
    *,
    payment_method,
    delivery_method,
    contact_phone,
    delivery_address='',
    delivery_city='',
    delivery_city_ref='',
    delivery_warehouse='',
    delivery_warehouse_ref='',
    comment='',
):
    if not items:
        raise CheckoutError([_('Your cart is empty.')])
    if not payment_method.is_active or not delivery_method.is_active:
        raise CheckoutError([_('The selected payment or delivery method is no longer available.')])
    is_deferred = payment_method.kind == PaymentKind.DEFERRED
    is_courier = delivery_method.kind == DeliveryKind.COURIER
    if is_deferred and not can_use_deferred_payment(customer):
        raise CheckoutError([_('Deferred payment is not available for your account.')])
    needs_branch = is_courier and delivery.provider_requires_city()
    if is_courier and not needs_branch and not delivery_address.strip():
        raise CheckoutError([_('Enter a delivery address.')])

    estimate = {part.pk: part for part in annotate_sale_price(Part.objects.filter(pk__in=items), customer)}
    estimated_total = sum(
        (estimate[part_id].sale_price * quantity for part_id, quantity in items.items() if part_id in estimate),
        Decimal('0'),
    )
    try:
        quoted_delivery = get_delivery_cost(
            delivery_method, estimated_total, cart_weight(estimate, items), delivery_city_ref
        )
    except delivery.DeliveryError as error:
        raise CheckoutError([str(error)]) from error
    if needs_branch and not delivery_warehouse_ref:
        raise CheckoutError([_('Select a delivery branch.')])

    with transaction.atomic():
        stocks = lock_stock(items)
        parts = {part.pk: part for part in annotate_sale_price(Part.objects.filter(pk__in=items), customer)}
        errors = []
        for part_id, quantity in sorted(items.items()):
            part = parts.get(part_id)
            if part is None or not part.is_active:
                errors.append(_('Part #%(id)d is no longer sold.') % {'id': part_id})
                continue
            stock = stocks.get(part_id)
            available = stock.available if stock else 0
            if quantity > available:
                errors.append(
                    _('%(name)s (%(sku)s): only %(available)d pcs. available.')
                    % {'name': part.name, 'sku': part.sku, 'available': available}
                )
        if errors:
            raise CheckoutError(errors)

        items_total = sum((parts[part_id].sale_price * quantity for part_id, quantity in items.items()), Decimal('0'))
        delivery_cost = ZERO if items_total >= settings.FREE_DELIVERY_FROM else quoted_delivery
        total = items_total + delivery_cost

        if is_deferred:
            locked_customer = Customer.objects.select_for_update().get(pk=customer.pk)
            free_credit = get_free_credit(locked_customer)
            if total > free_credit:
                raise CheckoutError(
                    [
                        _('The order total %(total)s UAH exceeds your free credit limit %(free)s UAH.')
                        % {'total': format_money(total), 'free': format_money(free_credit)}
                    ]
                )

        order = Order.objects.create(
            customer=customer,
            status=Order.Status.NEW,
            payment_method=payment_method,
            delivery_method=delivery_method,
            delivery_address=delivery_address.strip() if is_courier else '',
            delivery_city=delivery_city.strip() if is_courier else '',
            delivery_city_ref=delivery_city_ref if is_courier else '',
            delivery_warehouse=delivery_warehouse.strip() if needs_branch else '',
            delivery_warehouse_ref=delivery_warehouse_ref if needs_branch else '',
            delivery_cost=delivery_cost,
            contact_phone=contact_phone,
            comment=comment.strip(),
            total=total,
        )
        OrderStatusChange.objects.create(
            order=order, status=Order.Status.NEW, changed_at=order.ordered_at, changed_by=customer.user
        )
        OrderItem.objects.bulk_create(
            OrderItem(order=order, part_id=part_id, quantity=quantity, sale_price=parts[part_id].sale_price)
            for part_id, quantity in sorted(items.items())
        )
        reserve(items)
        if not customer.phone:
            Customer.objects.filter(pk=customer.pk).update(phone=contact_phone)
        if is_courier and not customer.delivery_address:
            Customer.objects.filter(pk=customer.pk).update(delivery_address=delivery_address.strip())
        CartItem.objects.filter(cart__customer=customer).delete()
    return order


def refund_due(order):
    paid = CustomerPayment.objects.filter(order=order).aggregate(total=Sum('amount'))['total'] or ZERO
    refunded = CustomerRefund.objects.filter(order=order).aggregate(total=Sum('amount'))['total'] or ZERO
    return max(paid - refunded, ZERO)


def check_confirmation(order, customer):
    kind = order.payment_method.kind
    if kind == PaymentKind.ONLINE and order.status != Order.Status.PAID:
        raise StatusChangeError(_('The order %(number)s has not been paid yet.') % {'number': order.number})
    if kind == PaymentKind.DEFERRED:
        exposure = get_credit_exposure(customer)
        if exposure > customer.credit_limit:
            raise StatusChangeError(
                _(
                    'The order %(number)s exceeds the credit limit: used %(used)s UAH, '
                    'limit %(limit)s UAH, over by %(over)s UAH.'
                )
                % {
                    'number': order.number,
                    'used': format_money(exposure),
                    'limit': format_money(customer.credit_limit),
                    'over': format_money(exposure - customer.credit_limit),
                }
            )


def check_shipment(order, customer):
    if order.payment_method.kind != PaymentKind.DEFERRED:
        return
    overdue = get_overdue_orders(customer)
    if overdue:
        raise StatusChangeError(
            _('Order %(number)s cannot be shipped: the customer has overdue payments for %(amount)s UAH.')
            % {'number': order.number, 'amount': format_money(sum((item.balance for item in overdue), ZERO))}
        )
    exposure = get_credit_exposure(customer)
    if exposure > customer.credit_limit:
        raise StatusChangeError(
            _('Order %(number)s cannot be shipped: the customer exceeds the credit limit by %(over)s UAH.')
            % {'number': order.number, 'over': format_money(exposure - customer.credit_limit)}
        )


def change_order_status(order, status, user, reason='', expected_status=None, comment=''):
    with transaction.atomic():
        order = (
            Order.objects.select_for_update(of=('self',))
            .select_related('payment_method', 'delivery_method')
            .get(pk=order.pk)
        )
        if expected_status is not None and order.status != expected_status:
            raise StatusChangeError(
                _('The status of order %(number)s has already been changed.') % {'number': order.number}
            )
        if not order.can_change_to(status):
            raise StatusChangeError(
                _('The order %(number)s cannot be changed from “%(current)s” to “%(new)s”.')
                % {
                    'number': order.number,
                    'current': order.get_status_display(),
                    'new': Order.Status(status).label,
                }
            )
        update_fields = ['status', 'updated_at']
        changed_fields = ['status']
        refund = None
        if status == Order.Status.CONFIRMED:
            customer = Customer.objects.select_for_update().get(pk=order.customer_id)
            check_confirmation(order, customer)
        if status == Order.Status.CANCELLED:
            reason = reason.strip()
            if not reason:
                raise StatusChangeError(_('Enter a cancellation reason.'))
            order.cancel_reason = reason
            update_fields.append('cancel_reason')
            changed_fields.append('cancel_reason')
            quantities = {}
            for item in order.items.all():
                quantities[item.part_id] = quantities.get(item.part_id, 0) + item.quantity
            release(quantities)
            amount = refund_due(order)
            if amount > 0:
                refund = CustomerRefund.objects.create(
                    customer_id=order.customer_id, order=order, amount=amount, reason=reason, created_by=user
                )
        if status == Order.Status.SHIPPED:
            if (
                order.delivery_method.kind == DeliveryKind.COURIER
                and delivery.provider_creates_waybills()
                and not order.waybill_number
            ):
                raise StatusChangeError(
                    _('Create a waybill for order %(number)s before shipping.') % {'number': order.number}
                )
            check_shipment(order, Customer.objects.select_for_update().get(pk=order.customer_id))
            try:
                ship_order_items(order, user)
            except WarehouseError as error:
                raise StatusChangeError(str(error)) from error
            order.shipped_at = timezone.now()
            update_fields.append('shipped_at')
        order.status = status
        order.save(update_fields=update_fields)
        OrderStatusChange.objects.create(
            order=order,
            status=status,
            changed_by=user,
            comment=order.cancel_reason if status == Order.Status.CANCELLED else comment.strip(),
        )
        LogEntry.objects.log_actions(
            user_id=user.pk,
            queryset=[order],
            action_flag=CHANGE,
            change_message=[{'changed': {'fields': changed_fields}}],
            single_object=True,
        )
        if status == Order.Status.CONFIRMED:
            notify_customer(order.customer, 'order_confirmed', {'order': order})
        if status == Order.Status.CANCELLED:
            notify_customer(order.customer, 'order_cancelled', {'order': order, 'refund': refund})
    return order


def review_return(customer_return, approve, user, comment=''):
    comment = comment.strip()
    with transaction.atomic():
        customer_return = (
            CustomerReturn.objects.select_for_update()
            .select_related('order_item__order__customer__user', 'order_item__part')
            .get(pk=customer_return.pk)
        )
        if customer_return.status != CustomerReturn.Status.REQUESTED:
            raise ReturnReviewError(
                _('The return request %(number)s has already been reviewed.') % {'number': customer_return.number}
            )
        if not approve and not comment:
            raise ReturnReviewError(_('Enter the reason for the rejection.'))
        customer_return.status = CustomerReturn.Status.APPROVED if approve else CustomerReturn.Status.REJECTED
        customer_return.manager_comment = comment
        customer_return.reviewed_by = user
        customer_return.reviewed_at = timezone.now()
        customer_return.save(update_fields=['status', 'manager_comment', 'reviewed_by', 'reviewed_at', 'updated_at'])
        LogEntry.objects.log_actions(
            user_id=user.pk,
            queryset=[customer_return],
            action_flag=CHANGE,
            change_message=[{'changed': {'fields': ['status', 'manager_comment']}}],
            single_object=True,
        )
        notify_customer(
            customer_return.order_item.order.customer,
            'return_approved' if approve else 'return_rejected',
            {'return': customer_return},
        )
    return customer_return


def return_deadline(order):
    if order.status not in Order.SHIPPED_STATUSES or order.shipped_at is None:
        return None
    return timezone.localdate(order.shipped_at) + timedelta(days=settings.RETURN_PERIOD_DAYS)


def create_return_request(customer, order, lines, comment=''):
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(pk=order.pk, customer=customer).first()
        if order is None:
            raise ReturnRequestError([_('Order not found.')])
        deadline = return_deadline(order)
        if deadline is None:
            raise ReturnRequestError([_('Only shipped orders can be returned.')])
        if deadline < timezone.localdate():
            raise ReturnRequestError(
                [_('The return period ended on %(date)s.') % {'date': date_format(deadline, 'SHORT_DATE_FORMAT')}]
            )
        items = {item.pk: item for item in order.items.select_for_update().select_related('part').order_by('pk')}
        requested = {item_id: line for item_id, line in lines.items() if line[0]}
        if not requested:
            raise ReturnRequestError([_('Select at least one part to return.')])

        returned = returned_quantities(items)
        errors = []
        for item_id, (quantity, reason) in sorted(requested.items()):
            item = items.get(item_id)
            if item is None:
                errors.append(_('The part is not in this order.'))
                continue
            available = item.quantity - returned.get(item_id, 0)
            if quantity < 0 or quantity > available:
                errors.append(
                    _('%(name)s: you can return at most %(available)d pcs.')
                    % {'name': item.part.name, 'available': available}
                )
            if reason is None or not reason.is_active:
                errors.append(_('%(name)s: select a return reason.') % {'name': item.part.name})
        if errors:
            raise ReturnRequestError(errors)

        today = timezone.localdate()
        return CustomerReturn.objects.bulk_create(
            CustomerReturn(
                order_item=items[item_id],
                quantity=quantity,
                reason=reason,
                return_date=today,
                refund_amount=items[item_id].sale_price * quantity,
                status=CustomerReturn.Status.REQUESTED,
                comment=comment.strip(),
            )
            for item_id, (quantity, reason) in sorted(requested.items())
        )


def returned_quantities(item_ids):
    rows = (
        CustomerReturn.objects.filter(order_item_id__in=list(item_ids))
        .exclude(status=CustomerReturn.Status.REJECTED)
        .values('order_item_id')
        .annotate(total=Sum('quantity'))
    )
    return {row['order_item_id']: row['total'] for row in rows}
