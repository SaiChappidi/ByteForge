# ByteForge — local PC parts storefront

**Selected exam option:** Option 1 — AI-assisted software development  
**Student:** Sai Chappidi  
**Business:** ByteForge, a fictional curated PC hardware retailer.

## Run locally

Requirements: Python 3.10 or newer, MySQL Server 8.0 or newer, and the Python connector in `requirements.txt`. Product/hero photos and optional Google Fonts need an internet connection; system font fallbacks are included.

Install the MySQL Community Server for Windows using the [official MySQL Installer](https://dev.mysql.com/downloads/installer/). Start the MySQL service, then use MySQL Workbench or the MySQL command line to create a dedicated database and local application account:

```sql
CREATE DATABASE byteforge CHARACTER SET utf8mb4;
CREATE USER 'byteforge'@'127.0.0.1' IDENTIFIED BY 'choose-a-local-password';
GRANT ALL PRIVILEGES ON byteforge.* TO 'byteforge'@'127.0.0.1';
```

Install the Python driver and configure the local connection in PowerShell:

```powershell
cd E:\Final
python -m pip install -r requirements.txt
$env:MYSQL_HOST='127.0.0.1'
$env:MYSQL_PORT='3306'
$env:MYSQL_USER='byteforge'
$env:MYSQL_PASSWORD='choose-a-local-password'
$env:MYSQL_DATABASE='byteforge'
python run.py
```

Open <http://127.0.0.1:8000>. On startup, the app applies `sql/schema.sql` and seeds five products from `sql/seed.sql` if the catalog is empty. The seed uses `INSERT IGNORE`, so rerunning it does not reset existing stock. Stop the server with Ctrl+C. To use another port, set `$env:PORT='8001'` before running it. These environment settings apply to the current PowerShell window only.

The database scripts are part of the source repository: `sql/schema.sql` defines the three InnoDB tables, primary and foreign keys, checks, and index; `sql/seed.sql` inserts the five initial catalog items. To inspect or execute them manually in MySQL Workbench, connect to the local server, select the `byteforge` schema, open and run `schema.sql` first, then open and run `seed.sql`. The app runs these scripts automatically at startup, so manual execution is optional.

### Use the storefront on another computer

Copy the project folder to the other computer. Install Python 3.10 or newer, MySQL Server, and the Python connector there. Create the `byteforge` database and account using the SQL above. In PowerShell, set the same `MYSQL_*` connection values, install the requirements, and run `python run.py`.

To carry over database contents, stop the app and export the source database, then import it on the target MySQL server. In PowerShell on the source computer, run `mysqldump -h 127.0.0.1 -u byteforge -p byteforge > byteforge-backup.sql`; copy that SQL file to the target computer, then run `mysql -h 127.0.0.1 -u byteforge -p byteforge < byteforge-backup.sql` there. Enter the database account password when prompted. Copying the project folder alone does not copy database records. Each separate MySQL server has its own inventory and order history unless you configure both app instances to use the same server. Product and hero photos still need an internet connection. The previous SQLite file at `data/byteforge.sqlite3`, if present, is left untouched and is not automatically imported.

## Run tests

In another terminal:

```powershell
cd E:\Final
python -m unittest discover -s tests -v
```

The suite explicitly uses a temporary SQLite database so it does not need a MySQL server. It checks seed data, listing image/source URLs, catalog lookup, order persistence, order-line persistence, inventory reduction, validation, duplicate cart lines, and insufficient-stock rollback. The storefront itself defaults to MySQL.

## Architecture and APIs

```mermaid
flowchart LR
  Customer[Customer browser] -->|HTML CSS JS| UI[Presentation tier<br/>web/]
  UI -->|GET products| Inventory[Inventory REST API<br/>/api/inventory/products]
  UI -->|POST order| Orders[Order processing REST API<br/>/api/orders]
  Orders -->|availability check + atomic write| DB[(MySQL InnoDB database)]
  Inventory -->|catalog and quantities| DB
  DB -->|order confirmation and mock payment reference| UI
```

`run.py` hosts the presentation assets and exposes two distinct REST API surfaces on localhost. The inventory API owns product listing, name search, and ID lookup. The order API validates customer/shipping/payment references and quantities, checks available stock, then persists the order, items, and stock decrements in a single MySQL/InnoDB transaction. A database constraint and conditional stock update are extra safeguards. If any item is short, the transaction rolls back without partial stock changes. MySQL is the local persistent relational data tier; the SQLite adapter is retained for isolated automated tests only.

| Method | URI | Purpose |
|---|---|---|
| GET | `/api/inventory/products` | Inventory service list; optional `?q=` name/category search |
| GET | `/api/products` | Presentation-friendly product catalog |
| GET | `/api/products/{id}` | Product lookup by ID |
| POST | `/api/orders` | Validate and atomically persist order; returns unique confirmation and mock payment reference |
| GET | `/api/orders` | List persisted order summaries for local verification |
| GET | `/api/orders/{confirmation}` | Retrieve saved order and line items |
| GET | `/health` | Local health check |

### Inspect the database in MySQL Workbench

Open the `Local instance MySQL80` connection, refresh the **SCHEMAS** panel, expand the `byteforge` schema, then expand **Tables**. Right-click `products`, `orders`, or `order_items` and choose **Select Rows – Limit 1000** to view its records.

To inspect records with SQL, open a new SQL tab, paste a query below into the editor, and click the lightning-bolt **Execute** button:

```sql
USE byteforge;

SELECT id, name, quantity, price_cents
FROM products;

SELECT confirmation, customer_name, email, address, city, region,
       postal_code, total_cents, status, created_at
FROM orders
ORDER BY created_at DESC;

SELECT o.confirmation, i.product_name, i.quantity,
       i.unit_price_cents, i.line_total_cents
FROM orders AS o
JOIN order_items AS i ON i.order_id = o.id
ORDER BY o.created_at DESC;
```

The `orders` and `order_items` tables remain empty until an order is placed through the storefront. Use synthetic checkout details only.

### Product catalog

| Product | Initial quantity | Demo price |
|---|---:|---:|
| Patriot Viper Venom DDR5 16GB (2×8GB, 6000MT/s CL36) | 22 | $244.99 |
| Alienware Aurora ACT1250 (RTX 5080, Ultra 9 285, 32GB, 1TB SSD) | 7 | $3,349.98 |
| ASUS TUF Gaming GeForce RTX 5090 OC (32GB GDDR7) | 3 | $3,299.99 |
| Intel Core Ultra 7 270K Plus (24 cores) | 12 | $399.99 |
| ARCTIC Liquid Freezer III Pro 360 A-RGB | 14 | $119.99 |

Names and specifications match the supplied Amazon listings; the product cards link to those pages. Prices shown are illustrative local demo prices and do not update from Amazon. Stock is synthetic local inventory. Product images are loaded from Amazon's image host. The home hero uses a non-generated Unsplash photograph by Nick Honiss: [Green-Lit Desktop Computer Setup](https://unsplash.com/photos/a-desktop-computer-sitting-on-top-of-a-desk-ejE0qh4Pb2Q). An internet connection is required to load the photos; app services and data remain local. Payment is simulated. The browser sends only a method and final four digits; raw card/CVV values are not included in the order request or stored. Do not enter real payment details.

## Cloud mapping

| Local component | Example cloud-native counterpart |
|---|---|
| Local static UI | S3 + CloudFront, or a managed web host |
| `/api/inventory/*` and `/api/products/*` | API Gateway + Lambda/container inventory service |
| `/api/orders*` | API Gateway + Lambda/container order service |
| Local MySQL/InnoDB database | Amazon RDS for MySQL |
| MySQL transaction | RDS transaction with row locking / conditional stock updates |
| Local server log | CloudWatch Logs and metrics |

This is a single-process local teaching implementation. It binds to loopback only and has no production authentication, real payment processing, rate limiting, or multi-host coordination. The local MySQL password is supplied through environment variables rather than committed to the project. Production deployment would add managed secrets, those controls, backups, and a managed relational database.

## Review notes and known limitations

- A short-stock order is checked before inserting rows, then stock updates and order persistence occur inside one transaction. Unit/integration tests exercise rollback.
- Duplicate product lines in one request are consolidated before availability checks.
- Customer fields are required and email format receives a simple check; a production checkout should use stronger address, phone, and identity validation.
- Product quantity displayed in the browser is informational; the order API rechecks quantity at submit time.
- The fictional leadership profiles and business claims are clearly illustrative.
- The checkout controls are a demo only. No real payment processor is contacted and no actual charge occurs.
- No user-provided external source code or product feeds are included. The visual direction adapts the public Peak template's dark/light contrast, editorial oversized typography, sparse product grid, and bold product hero to PC hardware. It does not copy the template's source files or imagery.

## AI-use disclosure

OpenAI Codex in ChatGPT Work Mode was used to draft this implementation, tests, report, and prompt log. The student is responsible for reviewing and verifying the deliverables. The included prompt log records the project instructions and follow-ups used in this session; the final review and test outcome are recorded in `REPORT.md`.
