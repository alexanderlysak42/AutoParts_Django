import random
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from django.test import override_settings
from django.utils import timezone
from faker import Faker

from accounts import roles
from accounts.services import sync_roles, sync_staff_flag
from catalog.models import Part
from core.choices import DeliveryKind, PaymentKind
from core.notifications import muted
from customers.models import Customer
from customers.services import register_customer
from finance.models import CustomerPayment, CustomerRefund, SupplierPayment
from finance.payments import pay_refund, register_customer_payment, register_supplier_payment
from finance.services import get_credit_exposure, get_overdue_orders
from integrations.models import PaymentTransaction
from orders.models import CustomerReturn, Order, OrderStatusChange
from orders.services import (
    CheckoutError,
    ReturnReviewError,
    StatusChangeError,
    change_order_status,
    create_return_request,
    place_order,
    review_return,
)
from pricing.models import PriceGroup, WholesalePrice
from purchasing.models import Purchase, PurchaseItem, Supplier, SupplierOffer, SupplierReturn
from purchasing.services import create_shortage_purchases, shortage_queryset
from references.models import DeliveryMethod, PaymentMethod, ReturnReason
from warehouse.models import LowStockNotification, Stock, StockMovement
from warehouse.services import receive_customer_return, receive_purchase, ship_supplier_return

SEED = 42
DEMO_DOMAIN = 'demo.ua'
DEMO_PASSWORD = 'Demo12345678'
MOBILE_OPERATOR_CODES = ('50', '63', '66', '67', '68', '73', '93', '95', '96', '97', '98', '99')
PART_COUNT = 200
PERSON_COUNT = 18
COMPANY_COUNT = 5
SUPPLIER_COUNT = 6
WHOLESALE_PART_COUNT = 10
SHORTAGE_SHARE = 0.15
ORDER_PEOPLE = 10
ORDER_COMPANIES = 5
RETURN_COUNT = 5
REJECTION_COMMENT = 'Термін повернення не порушено, але деталь має сліди встановлення.'

STATUS_PATHS = {
    Order.Status.NEW: [],
    Order.Status.CONFIRMED: [Order.Status.CONFIRMED],
    Order.Status.ASSEMBLED: [Order.Status.CONFIRMED, Order.Status.ASSEMBLED],
    Order.Status.SHIPPED: [Order.Status.CONFIRMED, Order.Status.ASSEMBLED, Order.Status.SHIPPED],
    Order.Status.COMPLETED: [
        Order.Status.CONFIRMED,
        Order.Status.ASSEMBLED,
        Order.Status.SHIPPED,
        Order.Status.COMPLETED,
    ],
    Order.Status.CANCELLED: [Order.Status.CANCELLED],
}
FINAL_STATUSES = [
    Order.Status.NEW,
    Order.Status.CONFIRMED,
    Order.Status.ASSEMBLED,
    Order.Status.SHIPPED,
    Order.Status.SHIPPED,
    Order.Status.COMPLETED,
    Order.Status.COMPLETED,
    Order.Status.COMPLETED,
    Order.Status.CANCELLED,
]
CANCEL_REASONS = ['Клієнт відмовився від замовлення', 'Дублікат замовлення', 'Не вдалося зв’язатися з клієнтом']

STAFF = [
    ('sales', roles.SALES_MANAGER),
    ('purchasing', roles.PURCHASING_MANAGER),
    ('accountant', roles.ACCOUNTANT),
    ('warehouse', roles.WAREHOUSE_KEEPER),
    ('admin', roles.ADMINISTRATOR),
]

PRICE_GROUPS = [('СТО', 10), ('Магазин', 15), ('Оптовик', 20)]

MANUFACTURERS = [
    'Bosch',
    'MAHLE',
    'MANN-FILTER',
    'Valeo',
    'TRW',
    'Brembo',
    'NGK',
    'Denso',
    'SKF',
    'Febi Bilstein',
    'Sachs',
    'Monroe',
    'Gates',
    'LuK',
]

CATEGORIES = {
    'Фільтр масляний': (150, 600),
    'Фільтр повітряний': (200, 900),
    'Фільтр салону': (180, 700),
    'Фільтр паливний': (250, 1200),
    'Колодки гальмівні передні': (600, 2500),
    'Колодки гальмівні задні': (500, 2000),
    'Диск гальмівний': (900, 4000),
    'Амортизатор передній': (1500, 6000),
    'Амортизатор задній': (1200, 5000),
    'Свічка запалювання': (120, 600),
    'Ремінь ГРМ': (600, 2500),
    'Помпа охолодження': (1200, 4500),
    'Підшипник маточини': (700, 3000),
    'Комплект зчеплення': (3500, 12000),
}

User = get_user_model()


def money(value):
    return Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class Command(BaseCommand):
    help = 'Fill the database with demo data'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help='Delete existing data and seed again')

    def handle(self, *args, **options):
        with (
            override_settings(
                DELIVERY_PROVIDER='integrations.delivery.FlatRateProvider',
                PAYMENT_PROVIDER='integrations.payments.StubPaymentProvider',
            ),
            transaction.atomic(),
        ):
            if options['reset']:
                self.reset()
            elif Part.objects.exists() or User.objects.filter(email__endswith=f'@{DEMO_DOMAIN}').exists():
                self.stdout.write(self.style.WARNING('Data already exists. Run with --reset to recreate demo data.'))
                return
            self.rng = random.Random(SEED)
            self.fake = Faker('uk_UA')
            self.fake.seed_instance(SEED)
            self.used_edrpou = set(Customer.objects.exclude(edrpou='').values_list('edrpou', flat=True))
            with muted():
                self.seed()
        self.print_summary()

    def reset(self):
        PaymentTransaction.objects.all().delete()
        LowStockNotification.objects.all().delete()
        StockMovement.objects.all().delete()
        Stock.objects.all().delete()
        CustomerRefund.objects.all().delete()
        CustomerPayment.objects.all().delete()
        SupplierPayment.objects.all().delete()
        CustomerReturn.objects.all().delete()
        SupplierReturn.objects.all().delete()
        OrderStatusChange.objects.all().delete()
        Order.objects.all().delete()
        Purchase.objects.all().delete()
        SupplierOffer.objects.all().delete()
        WholesalePrice.objects.all().delete()
        Customer.objects.filter(user__email__endswith=f'@{DEMO_DOMAIN}').delete()
        Customer.objects.update(price_group=None)
        PriceGroup.objects.all().delete()
        Supplier.objects.all().delete()
        Part.objects.all().delete()
        User.objects.filter(email__endswith=f'@{DEMO_DOMAIN}').delete()

    def seed(self):
        sync_roles()
        self.staff = self.create_staff()
        self.price_groups = [
            PriceGroup.objects.create(name=name, discount_percent=discount) for name, discount in PRICE_GROUPS
        ]
        self.suppliers = self.create_suppliers()
        self.parts = self.create_parts()
        offer_prices = self.create_offers()
        self.create_wholesale_prices()
        self.create_stock(offer_prices)
        self.create_people()
        self.create_companies()
        self.create_orders()
        self.create_purchasing()
        self.create_finance()

    def create_staff(self):
        staff = {}
        for login, role in STAFF:
            user = User.objects.create_user(
                f'{login}@{DEMO_DOMAIN}',
                DEMO_PASSWORD,
                first_name=self.fake.first_name(),
                last_name=self.fake.last_name(),
            )
            user.groups.add(Group.objects.get(name=role))
            sync_staff_flag(user)
            staff[role] = user
        return staff

    def unique_edrpou(self):
        while True:
            edrpou = str(self.rng.randint(10_000_000, 99_999_999))
            if edrpou not in self.used_edrpou:
                self.used_edrpou.add(edrpou)
                return edrpou

    def phone(self):
        operator = self.rng.choice(MOBILE_OPERATOR_CODES)
        return f'+380{operator}{self.rng.randint(1_000_000, 9_999_999)}'

    def create_suppliers(self):
        return [
            Supplier.objects.create(
                name=self.fake.unique.company(),
                address=self.fake.address(),
                phone=self.phone(),
                edrpou=self.unique_edrpou(),
            )
            for _ in range(SUPPLIER_COUNT)
        ]

    def create_parts(self):
        skus = set()
        parts = []
        while len(parts) < PART_COUNT:
            category = self.rng.choice(list(CATEGORIES))
            low, high = CATEGORIES[category]
            manufacturer = self.rng.choice(MANUFACTURERS)
            sku = f'{manufacturer[:3].upper()}-{self.rng.randint(1000, 9999)}.{self.rng.randint(10, 99)}'
            if sku in skus:
                continue
            skus.add(sku)
            parts.append(
                Part(
                    sku=sku,
                    sku_normalized=Part.normalize_sku(sku),
                    name=f'{category} {manufacturer}',
                    manufacturer=manufacturer,
                    retail_price=money(self.rng.uniform(low, high)),
                )
            )
        return Part.objects.bulk_create(parts)

    def create_offers(self):
        offers = []
        offer_prices = {}
        for part in self.parts:
            for supplier in self.rng.sample(self.suppliers, self.rng.randint(1, 3)):
                price = money(part.retail_price * Decimal(str(self.rng.uniform(0.55, 0.75))))
                offers.append(SupplierOffer(supplier=supplier, part=part, purchase_price=price))
                offer_prices.setdefault(part.pk, []).append(price)
        SupplierOffer.objects.bulk_create(offers)
        return offer_prices

    def create_wholesale_prices(self):
        prices = [
            WholesalePrice(
                part=part,
                price_group=group,
                price=money(part.retail_price * (100 - Decimal(group.discount_percent) - 5) / 100),
            )
            for part in self.rng.sample(self.parts, WHOLESALE_PART_COUNT)
            for group in self.price_groups
        ]
        WholesalePrice.objects.bulk_create(prices)

    def create_stock(self, offer_prices):
        stocks = []
        movements = []
        keeper = self.staff[roles.WAREHOUSE_KEEPER]
        for part in self.parts:
            min_quantity = self.rng.choice([2, 5, 10])
            if self.rng.random() < SHORTAGE_SHARE:
                quantity = self.rng.randint(0, min_quantity - 1)
            else:
                quantity = self.rng.randint(min_quantity, 60)
            average_cost = min(offer_prices[part.pk])
            stocks.append(Stock(part=part, quantity=quantity, min_quantity=min_quantity, average_cost=average_cost))
            if quantity:
                movements.append(
                    StockMovement(
                        part=part,
                        movement_type=StockMovement.Type.ADJUSTMENT,
                        quantity=quantity,
                        performed_by=keeper,
                    )
                )
        Stock.objects.bulk_create(stocks)
        StockMovement.objects.bulk_create(movements)

    def create_people(self):
        for number in range(1, PERSON_COUNT + 1):
            register_customer(
                email=f'client{number:02d}@{DEMO_DOMAIN}',
                password=DEMO_PASSWORD,
                customer_type=Customer.Type.PERSON,
                first_name=self.fake.first_name_male(),
                last_name=self.fake.last_name_male(),
                middle_name=self.fake.middle_name_male(),
                phone=self.phone(),
                delivery_address=self.fake.address(),
            )

    def create_companies(self):
        for number in range(1, COMPANY_COUNT + 1):
            register_customer(
                email=f'company{number}@{DEMO_DOMAIN}',
                password=DEMO_PASSWORD,
                customer_type=Customer.Type.COMPANY,
                company_name=self.fake.unique.company(),
                edrpou=self.unique_edrpou(),
                contact_person=self.fake.name(),
                phone=self.phone(),
                delivery_address=self.fake.address(),
                price_group=self.price_groups[number % len(self.price_groups)] if number < COMPANY_COUNT else None,
                credit_limit=money(self.rng.choice([20_000, 50_000, 100_000])),
                payment_delay_days=self.rng.choice([7, 14, 30]),
            )

    def load_references(self):
        self.payment_methods = {method.kind: method for method in PaymentMethod.objects.filter(is_active=True)}
        self.delivery_methods = list(DeliveryMethod.objects.filter(is_active=True))
        self.return_reasons = list(ReturnReason.objects.filter(is_active=True))

    def create_orders(self):
        self.load_references()
        self.manager = self.staff[roles.SALES_MANAGER]
        self.now = timezone.now()
        self.shipped_orders = []
        people = list(Customer.objects.filter(type=Customer.Type.PERSON).order_by('pk')[:ORDER_PEOPLE])
        companies = list(Customer.objects.filter(type=Customer.Type.COMPANY).order_by('pk')[:ORDER_COMPANIES])
        for customer in people + companies:
            for _number in range(self.rng.randint(2, 5)):
                self.create_order(customer)
        self.create_payments()
        self.create_returns()
        self.create_queue()

    def pick_items(self):
        available = list(
            Stock.objects.filter(part__is_active=True, quantity__gt=0)
            .order_by('part_id')
            .values_list('part_id', 'quantity', 'reserved')
        )
        choices = [(part_id, quantity - reserved) for part_id, quantity, reserved in available if quantity > reserved]
        return {
            part_id: self.rng.randint(1, min(free, 3))
            for part_id, free in self.rng.sample(choices, self.rng.randint(1, 3))
        }

    def create_order(self, customer):
        items = self.pick_items()
        is_company = customer.type == Customer.Type.COMPANY
        payment_method = (
            self.payment_methods[PaymentKind.DEFERRED]
            if is_company and self.rng.random() < 0.7
            else self.payment_methods[PaymentKind.ON_DELIVERY]
        )
        delivery_method = self.rng.choice(self.delivery_methods)
        try:
            order = place_order(
                customer,
                items,
                payment_method=payment_method,
                delivery_method=delivery_method,
                contact_phone=f'+38050{self.rng.randint(1_000_000, 9_999_999)}',
                delivery_address=customer.delivery_address or 'Київ',
            )
        except CheckoutError:
            return
        status = self.rng.choice(FINAL_STATUSES)
        for step in STATUS_PATHS[status]:
            reason = self.rng.choice(CANCEL_REASONS) if step == Order.Status.CANCELLED else ''
            try:
                change_order_status(order, step, self.manager, reason)
            except StatusChangeError:
                break
        order.refresh_from_db()
        self.backdate(order, order.status, payment_method)

    def backdate(self, order, status, payment_method):
        shipped_days_ago = self.rng.choice([2, 5, 10, 20, 40, 60])
        if status in Order.SHIPPED_STATUSES:
            shipped_at = self.now - timedelta(days=shipped_days_ago, hours=self.rng.randint(0, 8))
            ordered_at = shipped_at - timedelta(days=self.rng.randint(1, 3), hours=self.rng.randint(1, 8))
        else:
            shipped_at = None
            ordered_at = self.now - timedelta(days=self.rng.randint(0, 4), hours=self.rng.randint(1, 8))
        changes = list(order.status_changes.order_by('changed_at', 'id'))
        step = ((shipped_at or self.now) - ordered_at) / max(len(changes), 1)
        for index, change in enumerate(changes):
            change.changed_at = ordered_at + step * index
            if change.status == Order.Status.SHIPPED:
                change.changed_at = shipped_at
            if change.status == Order.Status.COMPLETED:
                change.changed_at = shipped_at + timedelta(days=2)
        OrderStatusChange.objects.bulk_update(changes, ['changed_at'])
        Order.objects.filter(pk=order.pk).update(
            ordered_at=ordered_at,
            shipped_at=shipped_at,
            waybill_number=f'2045{self.rng.randint(10**9, 10**10 - 1)}' if shipped_at else '',
        )
        if shipped_at:
            self.shipped_orders.append((order.pk, payment_method, shipped_days_ago))

    def create_payments(self):
        payment_kinds = {
            PaymentKind.DEFERRED: CustomerPayment.Method.BANK_TRANSFER,
            PaymentKind.ON_DELIVERY: CustomerPayment.Method.CASH,
        }
        for order_id, payment_method, _days in self.shipped_orders:
            order = Order.objects.get(pk=order_id)
            if payment_method.kind == PaymentKind.DEFERRED:
                share = self.rng.choice([Decimal('0'), Decimal('0.5'), Decimal('1')])
            else:
                share = Decimal('1')
            amount = money(order.total * share)
            if amount:
                register_customer_payment(
                    order.customer,
                    amount,
                    payment_kinds[payment_method.kind],
                    self.staff[roles.ACCOUNTANT],
                    orders=[order],
                    paid_on=timezone.localdate(order.shipped_at),
                )

    def create_returns(self):
        recent = [order_id for order_id, _method, days in self.shipped_orders if days <= 10]
        for order_id in recent[:RETURN_COUNT]:
            order = Order.objects.get(pk=order_id)
            item = order.items.order_by('id').first()
            create_return_request(
                order.customer,
                order,
                {item.pk: (1, self.rng.choice(self.return_reasons))},
                'Деталь не підійшла до автомобіля',
            )
        last = CustomerReturn.objects.filter(status=CustomerReturn.Status.REQUESTED).order_by('-id').first()
        if last:
            try:
                review_return(last, False, self.manager, REJECTION_COMMENT)
            except ReturnReviewError:
                pass

    def place(self, customer, kind, delivery_kind=DeliveryKind.PICKUP):
        delivery_method = next(method for method in self.delivery_methods if method.kind == delivery_kind)
        try:
            return place_order(
                customer,
                self.pick_items(),
                payment_method=self.payment_methods[kind],
                delivery_method=delivery_method,
                contact_phone=customer.phone or self.phone(),
                delivery_address=customer.delivery_address or 'Київ',
            )
        except CheckoutError:
            return None

    def pay_online(self, order):
        change_order_status(order, Order.Status.AWAITING_PAYMENT, self.manager)
        register_customer_payment(
            order.customer,
            order.total,
            CustomerPayment.Method.CARD,
            self.staff[roles.ACCOUNTANT],
            orders=[order],
            external_transaction_id=f'demo-{order.pk}',
        )

    def create_queue(self):
        people = list(Customer.objects.filter(type=Customer.Type.PERSON).order_by('pk')[:4])
        for customer in people[:2]:
            self.place(customer, PaymentKind.ON_DELIVERY)
        paid = self.place(people[0], PaymentKind.ONLINE)
        if paid:
            self.pay_online(paid)
        waiting = self.place(people[1], PaymentKind.ONLINE)
        if waiting:
            change_order_status(waiting, Order.Status.AWAITING_PAYMENT, self.manager)
        for customer in people[2:4]:
            cancelled = self.place(customer, PaymentKind.ONLINE)
            if cancelled:
                self.pay_online(cancelled)
                change_order_status(cancelled, Order.Status.CANCELLED, self.manager, 'Деталь знято з виробництва')
        companies = list(Customer.objects.filter(type=Customer.Type.COMPANY).order_by('pk'))
        for company in companies:
            if company.user.email != f'company2@{DEMO_DOMAIN}' and get_overdue_orders(company):
                self.place(company, PaymentKind.DEFERRED)
                break
        over_limit = next(company for company in companies if company.user.email == f'company2@{DEMO_DOMAIN}')
        if self.place(over_limit, PaymentKind.DEFERRED):
            exposure = get_credit_exposure(over_limit)
            Customer.objects.filter(pk=over_limit.pk).update(credit_limit=money(exposure / 2))

    def offered_items(self, supplier, count):
        offers = list(SupplierOffer.objects.filter(supplier=supplier).order_by('part_id')[:count])
        return [(offer.part_id, offer.purchase_price) for offer in offers]

    def new_purchase(self, supplier, lines, user):
        purchase = Purchase.objects.create(supplier=supplier, created_by=user)
        PurchaseItem.objects.bulk_create(
            PurchaseItem(purchase=purchase, part_id=part_id, quantity_ordered=quantity, purchase_price=price)
            for part_id, price, quantity in lines
        )
        purchase.recalculate_total()
        purchase.status = Purchase.Status.PLACED
        purchase.save(update_fields=['status', 'updated_at'])
        return purchase

    def create_purchasing(self):
        buyer = self.staff[roles.PURCHASING_MANAGER]
        keeper = self.staff[roles.WAREHOUSE_KEEPER]
        suppliers = list(Supplier.objects.order_by('pk'))
        received = self.new_purchase(
            suppliers[0], [(part_id, price, 10) for part_id, price in self.offered_items(suppliers[0], 3)], buyer
        )
        items = list(received.items.order_by('id'))
        receive_purchase(
            received,
            {
                item.pk: (item.quantity_ordered - 2 if index == 0 else item.quantity_ordered)
                for index, item in enumerate(items)
            },
            keeper,
            close=True,
        )
        self.new_purchase(
            suppliers[1], [(part_id, price, 5) for part_id, price in self.offered_items(suppliers[1], 3)], buyer
        )
        create_shortage_purchases(list(shortage_queryset().order_by('part_id')[:6]), buyer)
        returned_item = items[1]
        supplier_return = SupplierReturn.objects.create(
            purchase_item=returned_item,
            quantity=1,
            reason=self.return_reasons[0],
            amount=returned_item.purchase_price,
        )
        ship_supplier_return(supplier_return, keeper)
        SupplierReturn.objects.create(
            purchase_item=items[2], quantity=1, reason=self.return_reasons[0], amount=items[2].purchase_price
        )
        requested = list(CustomerReturn.objects.filter(status=CustomerReturn.Status.REQUESTED).order_by('id')[:2])
        for customer_return in requested:
            review_return(customer_return, True, self.manager)
        if requested:
            receive_customer_return(requested[0], keeper)

    def create_finance(self):
        accountant = self.staff[roles.ACCOUNTANT]
        for purchase in Purchase.objects.exclude(status__in=[Purchase.Status.DRAFT, Purchase.Status.CANCELLED]):
            register_supplier_payment(
                purchase, money(purchase.total / 2), CustomerPayment.Method.BANK_TRANSFER, accountant
            )
        company = Customer.objects.filter(type=Customer.Type.COMPANY).order_by('pk').first()
        register_customer_payment(company, money(5000), CustomerPayment.Method.BANK_TRANSFER, accountant)
        refund = CustomerRefund.objects.filter(status=CustomerRefund.Status.PENDING).order_by('-id').first()
        if refund:
            pay_refund(refund, accountant)

    def print_summary(self):
        rows = [
            ('Price groups', PriceGroup.objects.count()),
            ('Suppliers', Supplier.objects.count()),
            ('Parts', Part.objects.count()),
            ('Supplier offers', SupplierOffer.objects.count()),
            ('Wholesale prices', WholesalePrice.objects.count()),
            ('Stock rows', Stock.objects.count()),
            ('Parts below minimum', sum(stock.is_below_minimum for stock in Stock.objects.all())),
            ('Individuals', Customer.objects.filter(type=Customer.Type.PERSON).count()),
            ('Companies', Customer.objects.filter(type=Customer.Type.COMPANY).count()),
            ('Orders', Order.objects.count()),
            ('Shipped orders', Order.objects.filter(status__in=Order.SHIPPED_STATUSES).count()),
            ('Customer payments', CustomerPayment.objects.count()),
            ('Return requests', CustomerReturn.objects.count()),
            ('Customer refunds', CustomerRefund.objects.count()),
            ('Purchases', Purchase.objects.count()),
            ('Low stock notifications', LowStockNotification.objects.filter(is_read=False).count()),
        ]
        self.stdout.write(self.style.SUCCESS('Demo data created.'))
        for title, count in rows:
            self.stdout.write(f'  {title}: {count}')
        self.stdout.write(f'Staff logins (password {DEMO_PASSWORD}):')
        for login, role in STAFF:
            self.stdout.write(f'  {login}@{DEMO_DOMAIN} - {role}')
