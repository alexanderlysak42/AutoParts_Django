# AutoParts

[![CI](https://github.com/alexanderlysak42/AutoParts_Django/actions/workflows/ci.yml/badge.svg)](https://github.com/alexanderlysak42/AutoParts_Django/actions/workflows/ci.yml)

Web platform for an auto parts shop: an online catalog and cabinet for retail (B2C) and company (B2B) customers, plus the internal back office for sales, purchasing, warehouse and accounting.

Interface languages: English (default) and Ukrainian. Українська версія: [README.uk.md](README.uk.md).

## Contents

1. [Project overview](#1-project-overview)
2. [Installation guide](#2-installation-guide)
3. [User guide](#3-user-guide)
4. [Administrator guide](#4-administrator-guide)

## 1. Project overview

### What the system does

- **Customers (B2C and B2B)** browse the catalog, search by SKU or name, see their own price, add parts to the cart, check out with a delivery and payment method, pay online, track orders, request returns within 14 days of shipment, and (companies) see their credit limit and debt.
- **Sales manager** processes new orders (confirm, cancel with a reason), checks credit limits for deferred payment, approves or rejects return requests, assigns price groups.
- **Purchasing manager** keeps suppliers and their offers, compares supplier prices, creates purchases (including from parts below minimum stock) and returns to suppliers.
- **Accountant** registers customer and supplier payments, sets credit limits, marks refunds as paid, follows receivables and payables, and builds financial reports.
- **Warehouse keeper** receives purchases, ships collected orders, receives approved customer returns, and watches stock levels and low-stock notifications.
- **Administrator** manages the catalog (including CSV/XLSX price import with a check mode), prices and price groups, references (payment and delivery methods, return reasons, order statuses), staff accounts and roles.

### Main rules

- Prices are stored with two decimal places. The order keeps the price at the moment of checkout.
- Stock is changed only by the warehouse service, and every change is written to the stock movement journal. Reserved quantity protects parts from being sold twice.
- Order statuses change only along allowed transitions; the history of changes is kept.
- Document numbers: orders `З-000123`, purchases `ЗК-`, customer returns `В-`, refunds to customers `ВК-`, customer payments `ПК-`, supplier payments `ОП-`, supplier returns `ВП-`.
- Phone numbers are stored in international format (E.164).

### Technology stack

- Python 3.14, Django 6.1, PostgreSQL 18, psycopg 3.
- Customer pages: Django templates with Bootstrap 5.
- Staff interface: Django admin with the Unfold theme.
- Exports: CSV, XLSX (openpyxl), PDF (ReportLab).
- Online payments: LiqPay by default; Monobank and WayForPay are also available. Delivery: Nova Poshta JSON API or a flat rate.

### Project layout

| App | Responsibility |
|---|---|
| `core` | shared models and services, admin base, exports, notifications, help page |
| `accounts` | users, roles and their permissions, login |
| `catalog` | parts, search, price list import |
| `pricing` | price groups and wholesale prices |
| `customers` | customers, profile, cabinet |
| `orders` | cart, checkout, order statuses, customer returns |
| `purchasing` | suppliers, offers, purchases, supplier returns |
| `warehouse` | stock, reserves, stock movements, low-stock notifications |
| `finance` | payments, refunds, receivables and payables |
| `integrations` | payment providers, delivery providers, waybills |
| `references` | payment methods, delivery methods, return reasons, order statuses |
| `reports` | financial reports |

Business logic lives in `services.py` modules; views, forms and admin only call them.

## 2. Installation guide

### Requirements

- Python 3.14
- PostgreSQL 18 (a ready-made Docker Compose file is in `../AutoPartsDocker/compose.yaml`)
- Git

### Development setup

1. Get the code and create a virtual environment:

   ```bash
   git clone <repository-url> AutoParts
   cd AutoParts
   python3.14 -m venv .venv
   .venv/bin/pip install -r requirements-dev.txt
   ```

2. Create the configuration file and fill in the database settings:

   ```bash
   cp .env.example .env
   ```

   Required: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `SECRET_KEY`. The other variables are described in [Environment variables](#environment-variables).

3. Start PostgreSQL. With Docker:

   ```bash
   cd ../AutoPartsDocker
   docker compose up -d db
   ```

4. Create the database schema, the roles and the demo data:

   ```bash
   .venv/bin/python manage.py migrate
   .venv/bin/python manage.py sync_roles
   .venv/bin/python manage.py seed_demo
   ```

   `seed_demo` fills an empty database and does nothing if data already exists. `seed_demo --reset` deletes the demo data and creates it again. Use it only in development.

   Demo accounts (password `Demo12345678`): staff `sales@demo.ua`, `purchasing@demo.ua`, `accountant@demo.ua`, `warehouse@demo.ua`, `admin@demo.ua`; customers `client01@demo.ua` … `client18@demo.ua`, company customers `company1@demo.ua` … `company5@demo.ua`.

5. Start the development server:

   ```bash
   .venv/bin/python manage.py runserver
   ```

   Open `http://127.0.0.1:8000/` for the shop and `http://127.0.0.1:8000/admin/` for the staff interface.

### Production setup

1. Install PostgreSQL 18, Python 3.14, Gunicorn and Nginx on an Ubuntu 24.04 server.
2. Set `DJANGO_SETTINGS_MODULE=autoparts.settings.prod` (it is the default in `wsgi.py`). Set `DEBUG` off through the settings module, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SECRET_KEY` and real payment and delivery settings. In production the stub payment provider is refused.
3. Install dependencies and apply the steps from the development setup: `migrate`, `sync_roles`, `collectstatic`, `compilemessages -l uk`. Do not run `seed_demo` in production.
4. Serve the application with Gunicorn behind Nginx. Nginx serves `/static/` and `/media/`. Use HTTPS (for example, Let's Encrypt): the production settings redirect to HTTPS and set HSTS.
5. Logs go to `logs/app.log` and `logs/errors.log` with rotation (10 MB × 10 files).
6. Schedule database backups (see [Backups](#backups)).

### Environment variables

| Variable | Purpose |
|---|---|
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection |
| `SECRET_KEY` | Django secret key (required) |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | comma-separated host names and origins (production) |
| `PUBLIC_BASE_URL` | public address of the site, used in payment callbacks |
| `DELIVERY_PROVIDER` | `integrations.delivery.FlatRateProvider` (default) or `integrations.delivery.NovaPoshtaProvider` |
| `NOVA_POSHTA_API_KEY`, `NOVA_POSHTA_SENDER_CITY_REF`, `NOVA_POSHTA_SERVICE_TYPE` | Nova Poshta API access |
| `NOVA_POSHTA_SENDER_REF`, `NOVA_POSHTA_SENDER_CONTACT_REF`, `NOVA_POSHTA_SENDER_ADDRESS_REF`, `NOVA_POSHTA_SENDER_PHONE` | sender data for waybills (print them with `manage.py np_sender`) |
| `NOVA_POSHTA_PAYER_TYPE`, `NOVA_POSHTA_PAYMENT_METHOD` | waybill payer and payment method |
| `PAYMENT_PROVIDER` | `integrations.payments.StubPaymentProvider` (development only), `LiqPayProvider`, `MonobankProvider` or `WayForPayProvider` |
| `LIQPAY_PUBLIC_KEY`, `LIQPAY_PRIVATE_KEY`, `LIQPAY_SANDBOX` | LiqPay keys; `LIQPAY_SANDBOX=1` uses test mode |
| `MONOBANK_TOKEN` | Monobank token |
| `WAYFORPAY_MERCHANT_ACCOUNT`, `WAYFORPAY_SECRET_KEY`, `WAYFORPAY_DOMAIN` | WayForPay settings |

### Updating a deployed version

```bash
git pull
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py sync_roles
.venv/bin/python manage.py compilemessages -l uk
.venv/bin/python manage.py collectstatic --noinput
```

Restart Gunicorn after the update.

### Backups

`scripts/backup_db.sh` creates a PostgreSQL dump in `BACKUP_DIR` (default `/var/backups/autoparts`) and deletes copies older than `BACKUP_RETENTION_DAYS` (default 30). `scripts/restore_db.sh <file>` restores a dump after the operator types `RESTORE`. Details are in [docs/backup.md](docs/backup.md).

### Tests and checks

```bash
.venv/bin/ruff format .
.venv/bin/ruff check .
.venv/bin/pytest
```

## 3. User guide

### Customer (retail and company)

**Registration and sign-in.** Open *Sign up*, enter your e-mail, name and password. Sign in with your e-mail and password. After five failed attempts sign-in is blocked for 15 minutes. If you forget the password, use *Forgot password?*: a link is sent to your e-mail.

**Catalog and search.** Open *Catalog* and search by SKU or name, or use the search box in the top bar. The price shown is your price: for a company with a price group it can be a wholesale price. Stock is shown as *In stock*, *Running low* or *On order*; exact quantities are not shown to customers.

**Cart and checkout.** Add parts to the cart. Quantities above the available stock show a warning and cannot be ordered. Open *Cart* → *Checkout* and choose:

- delivery: pickup, or Nova Poshta (city and branch are selected in the form, the price is calculated automatically; delivery is free above the threshold);
- payment: online by card, cash on delivery, or deferred payment (companies only, within the credit limit).

Enter the contact phone and the address. The order is created with the status *New*, and the prices are fixed at this moment.

**Online payment.** After checkout, or later from the order page, press *Pay online* and complete the payment on the provider's page. The order becomes *Paid* after the provider confirms the payment.

**My orders.** The list shows all orders with their status. An order page shows the status history, the waybill number with a tracking link, and the return button.

**Returns.** Press *Return* on a shipped order, enter the quantity and the reason. A request can be made within 14 days of shipment. The status changes to *Approved* or *Rejected* (with the reason); after approval the returned goods are accepted by the warehouse and the amount is refunded or credited.

**Company cabinet.** Companies see the credit limit, the used and free limit, the debt and the overdue orders.

**Profile.** Change your contact details and address. The e-mail, company name, EDRPOU code and credit limit can be changed only by staff.

### Sales manager

1. Open *Orders*. The *Requires processing* queue shows new orders and paid orders.
2. Open an order to check the items, the customer and the delivery. For a company with deferred payment the page shows the debt and the credit limit.
3. Press *Confirm*. If the credit limit is exceeded, confirmation is blocked and the page shows the overage.
4. To cancel, press *Cancel* and enter a reason. If the order was paid, a refund document is created for the accountant.
5. Customer returns: open *Customer returns*, check the request and press *Approve* or *Reject* with a comment.
6. Customers: change contact details and assign a price group to a company customer.
7. Reports: *Financial reports* → *Sales and profit by part* or *by customer*. You see revenue and quantities; cost and profit are hidden.

### Purchasing manager

1. *Suppliers* and *Supplier offers*: keep the supplier list and the prices they offer for each part.
2. In a part card the offers are listed by price; the best one is highlighted.
3. *Purchases* → *Add*: choose a supplier, add parts. The price is taken from the supplier offer, and the total is calculated. Press *Place* when the order is sent to the supplier.
4. Low stock: in *Stock*, press *Create purchase* to make drafts for suppliers from parts below the minimum.
5. Supplier returns: *Supplier returns* → add a return for a purchase item.
6. Report: *Financial reports* → *Purchases by supplier*.

### Accountant

1. **Customer payments.** *Customer payments* → add a payment or use the *Register payment* action on an order list (the amount defaults to the remaining balance). A payment above the amount due becomes an advance.
2. **Supplier payments.** *Supplier payments* → choose a purchase and enter the amount. Partial payments are allowed.
3. **Refunds.** *Customer refunds* lists refunds to customers. After the money is paid out, use the action *Mark selected refunds as paid out*.
4. **Credit terms.** Set the credit limit and the deferral days of a company customer. Customers over the limit cannot get shipments.
5. **Reports.** *Financial reports* → choose a type and a period, then view on screen or export to CSV, XLSX or PDF. Types: profit by part, profit by customer, purchases by supplier, customer receivables, supplier payables.

### Warehouse keeper

1. **Receiving.** Open *Purchases*, choose a placed purchase and enter the actual quantities for each line. Partial receipt is allowed; the purchase becomes *Partially received* or *Received*. Shortages can be closed.
2. **Picking and shipment.** In *Orders*, use the *To assemble* filter, collect the order and change its status to *Assembled*. Then use *To ship*. Shipping reduces the stock and the reserve and fixes the unit cost. Orders with delivery need a waybill number first.
3. **Customer returns.** Accept approved returns in *Customer returns*. Defective items are not put back on stock.
4. **Supplier returns.** Ship an approved supplier return; the quantity is taken from the free stock (not reserved).
5. **Stock.** *Stock* shows quantities, reserves and minimum levels; *Stock movements* shows the journal. Low-stock items are listed in *Low stock notifications*.

### Help

Every role can open the built-in help page at `/help/` (link *Help* in the top bar): it describes the tasks of each role.

## 4. Administrator guide

### Access and roles

Staff accounts are created by the administrator in *Users* (role *Accounts → Users*). Each user has one role group:

| Role | Main work |
|---|---|
| Client | shop, cabinet (no access to the staff interface) |
| Sales Manager | orders, customers, customer returns, sales report |
| Purchasing Manager | suppliers, offers, purchases, supplier returns, low-stock list, supplier report |
| Accountant | payments, refunds, credit terms, all financial reports |
| Warehouse keeper | receiving, shipment, returns to and from stock, stock levels |
| Administrator | catalog, prices, references, users and roles |

Permissions are defined in `accounts/roles.py`. After changing them, run `manage.py sync_roles`. A user who is blocked (*inactive*) cannot sign in. Administrators do not see the cabinet.

### Catalog and prices

- *Catalog → Parts*: SKU (unique), name, manufacturer, retail price, minimum stock. Parts are deactivated, not deleted, when they have documents.
- *Import price list* (above the parts list): a CSV (UTF-8, separators `;`, `,` or tab) or XLSX file with columns `sku`, `name`, `manufacturer`, `retail_price` and optional `note`, `is_active`. Choose *Check only* first: the report lists errors by row and column. Limits: 5 MB and 10 000 rows. A sample file is in `docs/price_import_sample.csv`.
- *Price groups* and *Wholesale prices*: a company is assigned a group with a discount; a fixed wholesale price per part overrides the discount. A price group that has customers cannot be deleted.

### References (settings without code)

*References* holds payment methods, delivery methods, return reasons and order statuses. Each entry has names in Ukrainian and English, a sort order, and an active flag. Entries used by documents are not deleted: deactivate them instead. Order statuses can be renamed and colored, but the transitions between them are fixed in the system.

### Order statuses and transitions

| Document | From | To |
|---|---|---|
| Order | New | Awaiting payment, Confirmed, Cancelled |
| Order | Awaiting payment | Paid, Cancelled |
| Order | Paid | Confirmed, Cancelled |
| Order | Confirmed | Assembled, Cancelled |
| Order | Assembled | Shipped, Cancelled |
| Order | Shipped | Completed |
| Purchase | Draft | Placed, Cancelled |
| Purchase | Placed | Partially received, Received, Cancelled |
| Purchase | Partially received | Received |
| Customer return | Requested | Approved, Rejected |
| Customer return | Approved | Received at warehouse |
| Customer return | Received at warehouse | Refunded |
| Supplier return | Placed | Shipped |
| Supplier return | Shipped | Refund received |

The transitions are checked by the services, not only in the admin. A cancellation requires a reason.

### Reports and exports

*Financial reports* (accountant and administrator see everything; the sales and purchasing managers see their own reports only):

- **Sales and profit by part / by customer**: quantity, revenue, cost, profit and margin for shipped orders of the period, minus their returns.
- **Purchases by supplier**: ordered and received sums, returns, current payable.
- **Customer receivables** and **Supplier payables**: current balances.

Export to CSV, XLSX or PDF is offered on the report page. Cost and profit come from the average purchase cost at shipment.

### Logs and audit

- Every change made in the admin is recorded in the admin log (*Recent actions*).
- Order status changes are kept in the order history; warehouse movements are kept in the stock movement journal and cannot be edited or deleted.
- Application and error logs are written to `logs/app.log` and `logs/errors.log` in production.

### Security

- Passwords are stored as hashes. Failed sign-ins are counted per e-mail; after five failures sign-in is blocked for 15 minutes.
- Production runs over HTTPS with secure cookies and HSTS. Payment and delivery keys are read only on the server.
- Customers see only their own orders, payments and debts.
- Run `manage.py check --deploy` after every configuration change.

### Backups and restore

Run `scripts/backup_db.sh` every day (for example, from cron at 03:00). Keep copies on a different server or medium. To restore, run `scripts/restore_db.sh <file>`, type `RESTORE`, then run `migrate` and `sync_roles`. Check a restore on a separate database at least once a quarter. See [docs/backup.md](docs/backup.md).

### Maintenance commands

| Command | Purpose |
|---|---|
| `manage.py migrate` | apply database migrations |
| `manage.py sync_roles` | apply role permissions |
| `manage.py seed_demo [--reset]` | demo data (development only) |
| `manage.py find_city <name>` | find a Nova Poshta city reference |
| `manage.py np_sender` | print the sender references for `.env` |
| `manage.py compilemessages -l uk` | compile Ukrainian translations |

### Design decisions

The reasons behind the main rules (money types, warehouse model, cost method, payment and delivery integrations, roles) are in [docs/decisions.md](docs/decisions.md).
