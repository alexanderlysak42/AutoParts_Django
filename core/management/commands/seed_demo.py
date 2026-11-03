import random
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from faker import Faker

from accounts import roles
from accounts.services import sync_roles, sync_staff_flag
from catalog.models import Part
from customers.models import Customer
from customers.services import register_customer
from finance.models import CustomerPayment, SupplierPayment
from orders.models import CustomerReturn, Order
from pricing.models import PriceGroup, WholesalePrice
from purchasing.models import Purchase, Supplier, SupplierOffer, SupplierReturn
from warehouse.models import Stock, StockMovement

SEED = 42
DEMO_DOMAIN = 'demo.ua'
DEMO_PASSWORD = 'Demo-pass-2026'
PART_COUNT = 200
PERSON_COUNT = 18
COMPANY_COUNT = 5
SUPPLIER_COUNT = 6
WHOLESALE_PART_COUNT = 10
SHORTAGE_SHARE = 0.15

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
        with transaction.atomic():
            if options['reset']:
                self.reset()
            elif Part.objects.exists() or User.objects.filter(email__endswith=f'@{DEMO_DOMAIN}').exists():
                self.stdout.write(self.style.WARNING('Data already exists. Run with --reset to recreate demo data.'))
                return
            self.rng = random.Random(SEED)
            self.fake = Faker('uk_UA')
            self.fake.seed_instance(SEED)
            self.used_edrpou = set(Customer.objects.exclude(edrpou='').values_list('edrpou', flat=True))
            self.seed()
        self.print_summary()

    def reset(self):
        StockMovement.objects.all().delete()
        Stock.objects.all().delete()
        CustomerPayment.objects.all().delete()
        SupplierPayment.objects.all().delete()
        CustomerReturn.objects.all().delete()
        SupplierReturn.objects.all().delete()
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
        return self.fake.phone_number()[:20]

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
                price_group=self.price_groups[number % len(self.price_groups)],
                credit_limit=money(self.rng.choice([20_000, 50_000, 100_000])),
                payment_delay_days=self.rng.choice([7, 14, 30]),
            )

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
        ]
        self.stdout.write(self.style.SUCCESS('Demo data created.'))
        for title, count in rows:
            self.stdout.write(f'  {title}: {count}')
        self.stdout.write(f'Staff logins (password {DEMO_PASSWORD}):')
        for login, role in STAFF:
            self.stdout.write(f'  {login}@{DEMO_DOMAIN} — {role}')
