"""Local ByteForge storefront with MySQL persistence and SQLite test support."""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DB_BACKEND = os.environ.get("BYTEFORGE_DB_TYPE", "sqlite" if os.environ.get("BYTEFORGE_DB") else "mysql").lower()
DB_PATH = Path(os.environ.get("BYTEFORGE_DB", ROOT / "data" / "byteforge.sqlite3"))
if DB_BACKEND == "sqlite":
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
elif DB_BACKEND != "mysql":
    raise RuntimeError("BYTEFORGE_DB_TYPE must be either 'mysql' or 'sqlite'.")
DB_LOCK = threading.RLock()
US_STATE_CODES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
PRODUCTS = [
    ("ram-ddr5", "Patriot Viper Venom DDR5 16GB", "Memory", 244.99, 22, "16GB (2×8GB) · DDR5-6000 · CL36 · XMP 3.0 and EXPO", "#b9ff47", "RAM", "https://m.media-amazon.com/images/I/812JNZYiTbL._AC_SL1500_.jpg", "https://www.amazon.com/dp/B0GJ81P1YP"),
    ("forge-pc", "Alienware Aurora ACT1250", "Prebuilt PCs", 3349.98, 7, "RTX 5080 · Intel Core Ultra 9 285 · 32GB DDR5 · 1TB SSD", "#ff765e", "PC", "https://m.media-amazon.com/images/I/71MvbQRvOuL._AC_SL1500_.jpg", "https://www.amazon.com/dp/B0F9MPVT38"),
    ("rtx-5090", "ASUS TUF Gaming GeForce RTX 5090 OC", "Graphics", 3299.99, 3, "32GB GDDR7 · Factory overclocked · Multi-fan cooling", "#9d87ff", "GPU", "https://m.media-amazon.com/images/I/71JJ-iwHvXL._AC_SL1500_.jpg", "https://www.amazon.com/dp/B0HRFWG2XN"),
    ("intel-processor", "Intel Core Ultra 7 270K Plus", "Processors", 399.99, 12, "24 cores (8 P-cores + 16 E-cores) · Up to 5.5GHz", "#61d9ef", "CPU", "https://m.media-amazon.com/images/I/610BypdXLWL._AC_SL1500_.jpg", "https://www.amazon.com/dp/B0GMLJCBBM"),
    ("arctic-cooler", "ARCTIC Liquid Freezer III Pro 360 A-RGB", "Cooling", 119.99, 14, "360mm AIO · A-RGB · LGA1851, LGA1700, AM4 and AM5", "#ffb44d", "AIO", "https://m.media-amazon.com/images/I/61lSHQayebL._SL1500_.jpg", "https://www.amazon.com/dp/B0DLWFCVSD"),
]


class QueryResult:
    def __init__(self, cursor=None, rowcount=-1, lastrowid=None):
        self.cursor = cursor
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def fetchone(self):
        if self.cursor is None:
            return None
        try:
            return self.cursor.fetchone()
        finally:
            self.cursor.close()

    def fetchall(self):
        if self.cursor is None:
            return []
        try:
            return self.cursor.fetchall()
        finally:
            self.cursor.close()


class Database:
    def __init__(self, raw, backend):
        self.raw = raw
        self.backend = backend

    def execute(self, sql, params=()):
        if self.backend == "sqlite":
            return self.raw.execute(sql, params)
        cursor = self.raw.cursor(dictionary=True)
        cursor.execute(sql.replace("?", "%s"), params)
        if cursor.with_rows:
            return QueryResult(cursor=cursor, rowcount=cursor.rowcount, lastrowid=cursor.lastrowid)
        result = QueryResult(rowcount=cursor.rowcount, lastrowid=cursor.lastrowid)
        cursor.close()
        return result

    def executemany(self, sql, rows):
        if self.backend == "sqlite":
            return self.raw.executemany(sql, rows)
        cursor = self.raw.cursor()
        cursor.executemany(sql.replace("?", "%s"), rows)
        result = QueryResult(rowcount=cursor.rowcount, lastrowid=cursor.lastrowid)
        cursor.close()
        return result

    def begin_immediate(self):
        if self.backend == "sqlite":
            self.execute("BEGIN IMMEDIATE")
        else:
            self.raw.start_transaction()

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            self.rollback() if exc_type else self.commit()
        finally:
            self.close()


def connect():
    if DB_BACKEND == "sqlite":
        db = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout=15000")
        return Database(db, "sqlite")
    try:
        import mysql.connector
    except ImportError as exc:
        raise RuntimeError("MySQL mode needs mysql-connector-python. Run: python -m pip install -r requirements.txt") from exc
    raw = mysql.connector.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ.get("MYSQL_USER", "byteforge"),
        password=os.environ.get("MYSQL_PASSWORD", ""),
        database=os.environ.get("MYSQL_DATABASE", "byteforge"),
        autocommit=False,
        charset="utf8mb4",
    )
    return Database(raw, "mysql")


def execute_sql_script(db, path):
    """Execute a simple semicolon-delimited SQL setup script."""
    script = path.read_text(encoding="utf-8")
    for statement in script.split(";"):
        if statement.strip():
            db.execute(statement)


def initialize():
    with DB_LOCK, connect() as db:
        if DB_BACKEND == "sqlite":
            schema = ["""
        CREATE TABLE IF NOT EXISTS products (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
          price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
          quantity INTEGER NOT NULL CHECK(quantity >= 0), description TEXT NOT NULL,
          accent TEXT NOT NULL, badge TEXT NOT NULL, image_url TEXT NOT NULL DEFAULT '',
          source_url TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS orders (
          id TEXT PRIMARY KEY, confirmation TEXT NOT NULL UNIQUE,
          customer_name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL,
          address TEXT NOT NULL, city TEXT NOT NULL, region TEXT NOT NULL,
          postal_code TEXT NOT NULL, payment_reference TEXT NOT NULL,
          subtotal_cents INTEGER NOT NULL, shipping_cents INTEGER NOT NULL,
          total_cents INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'confirmed',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS order_items (
          id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL REFERENCES orders(id),
          product_id TEXT NOT NULL REFERENCES products(id), product_name TEXT NOT NULL,
          unit_price_cents INTEGER NOT NULL, quantity INTEGER NOT NULL CHECK(quantity > 0),
          line_total_cents INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);
        """]
            for statement in schema:
                db.raw.executescript(statement)
            existing_columns = {row[1] for row in db.execute("PRAGMA table_info(products)")}
            for column, definition in (("image_url", "TEXT NOT NULL DEFAULT ''"),
                                       ("source_url", "TEXT NOT NULL DEFAULT ''")):
                if column not in existing_columns:
                    db.execute(f"ALTER TABLE products ADD COLUMN {column} {definition}")
        else:
            execute_sql_script(db, ROOT / "sql" / "schema.sql")
        count_row = db.execute("SELECT COUNT(*) AS product_count FROM products").fetchone()
        if (count_row[0] if DB_BACKEND == "sqlite" else count_row["product_count"]) == 0:
            if DB_BACKEND == "sqlite":
                db.executemany("INSERT INTO products(id,name,category,price_cents,quantity,description,accent,badge,image_url,source_url) VALUES(?,?,?,?,?,?,?,?,?,?)", [
                    (pid, name, category, int(round(price * 100)), quantity, desc, accent, badge, image_url, source_url)
                    for pid, name, category, price, quantity, desc, accent, badge, image_url, source_url in PRODUCTS
                ])
            else:
                execute_sql_script(db, ROOT / "sql" / "seed.sql")
        else:
            db.executemany("UPDATE products SET name=?,category=?,price_cents=?,description=?,accent=?,badge=?,image_url=?,source_url=? WHERE id=?", [
                (name,category,int(round(price*100)),desc,accent,badge,image_url,source_url,pid)
                for pid,name,category,price,quantity,desc,accent,badge,image_url,source_url in PRODUCTS
            ])


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def inventory_products(search=""):
    with DB_LOCK, connect() as db:
        if search:
            rows = db.execute("SELECT * FROM products WHERE name LIKE ? OR category LIKE ? ORDER BY id",
                              (f"%{search}%", f"%{search}%")).fetchall()
        else:
            rows = db.execute("SELECT * FROM products ORDER BY id").fetchall()
        return [dict(id=r["id"], name=r["name"], category=r["category"],
                     priceCents=r["price_cents"], price=money(r["price_cents"]),
                     quantity=r["quantity"], description=r["description"],
                     accent=r["accent"], badge=r["badge"], imageUrl=r["image_url"],
                     sourceUrl=r["source_url"]) for r in rows]


def process_order(payload):
    required = ["customer", "shipping", "payment", "items"]
    if any(k not in payload for k in required):
        raise ValueError("Order must include customer, shipping, payment, and items.")
    customer, shipping, payment = payload["customer"], payload["shipping"], payload["payment"]
    for section, fields in ((customer, ["name", "email", "phone"]),
                            (shipping, ["address", "city", "region", "postalCode"])):
        if not isinstance(section, dict) or any(not str(section.get(f, "")).strip() for f in fields):
            raise ValueError("Please complete all customer and shipping fields.")
    if "@" not in customer["email"] or "." not in customer["email"].split("@")[-1]:
        raise ValueError("Enter a valid email address.")
    if len(customer["name"].strip()) < 2:
        raise ValueError("Enter your full name.")
    if len(re.sub(r"\D", "", customer["phone"])) < 10:
        raise ValueError("Enter a phone number with at least 10 digits.")
    if len(shipping["address"].strip()) < 5 or len(shipping["city"].strip()) < 2:
        raise ValueError("Enter a valid street address and city.")
    region = shipping["region"].strip().upper()
    if region not in US_STATE_CODES:
        raise ValueError("Enter a valid two-letter US state abbreviation.")
    if not re.fullmatch(r"[0-9]{5}", shipping["postalCode"].strip()):
        raise ValueError("Enter a five-digit ZIP code.")
    shipping["region"] = region
    if not isinstance(payment, dict) or payment.get("method") not in ("card", "wallet"):
        raise ValueError("Choose a supported simulated payment method.")
    if payment.get("method") == "card" and not payment.get("last4", "").isdigit():
        raise ValueError("Enter a valid simulated card number.")
    if not isinstance(payload["items"], list) or not payload["items"]:
        raise ValueError("Your cart is empty.")
    requested = {}
    try:
        for item in payload["items"]:
            pid, qty = item["productId"], int(item["quantity"])
            if qty < 1 or qty > 99:
                raise ValueError("Quantities must be between 1 and 99.")
            requested[pid] = requested.get(pid, 0) + qty
    except (KeyError, TypeError, InvalidOperation):
        raise ValueError("Cart contains an invalid item.")

    order_id, confirmation = str(uuid.uuid4()), "BF-" + secrets.token_hex(4).upper()
    # Only a processor-style mock reference is stored. Raw card and CVV are never accepted or persisted.
    payment_reference = "MOCK-" + secrets.token_hex(6).upper()
    with DB_LOCK, connect() as db:
        try:
            db.begin_immediate()
            products = {}
            for pid, qty in requested.items():
                product = db.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
                if product is None:
                    raise ValueError("A product in your cart is no longer available.")
                if product["quantity"] < qty:
                    raise ValueError(f"Only {product['quantity']} × {product['name']} remain. Update your cart and try again.")
                products[pid] = (product, qty)
            subtotal = sum(p["price_cents"] * q for p, q in products.values())
            shipping_cents = 0 if subtotal >= 10000 else 899
            db.execute("INSERT INTO orders(id,confirmation,customer_name,email,phone,address,city,region,postal_code,payment_reference,subtotal_cents,shipping_cents,total_cents) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (order_id, confirmation, customer["name"].strip(), customer["email"].strip(), customer["phone"].strip(),
                        shipping["address"].strip(), shipping["city"].strip(), shipping["region"].strip(),
                        shipping["postalCode"].strip(), payment_reference, subtotal, shipping_cents, subtotal + shipping_cents))
            for pid, (product, qty) in products.items():
                updated = db.execute("UPDATE products SET quantity=quantity-? WHERE id=? AND quantity>=?",
                                     (qty, pid, qty)).rowcount
                if updated != 1:
                    raise ValueError("Stock changed while processing your order. Please try again.")
                db.execute("INSERT INTO order_items(order_id,product_id,product_name,unit_price_cents,quantity,line_total_cents) VALUES(?,?,?,?,?,?)",
                           (order_id, pid, product["name"], product["price_cents"], qty, product["price_cents"] * qty))
            db.commit()
        except Exception:
            db.rollback()
            raise
    return {"id": order_id, "confirmation": confirmation, "paymentReference": payment_reference,
            "subtotalCents": subtotal, "shippingCents": shipping_cents, "totalCents": subtotal + shipping_cents,
            "total": money(subtotal + shipping_cents)}


class Handler(BaseHTTPRequestHandler):
    server_version = "ByteForgeLocal/1.0"
    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")
    def send_json(self, status, value):
        body = json.dumps(value, separators=(",", ":")).encode()
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
    def do_OPTIONS(self):
        self.send_response(204); self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS"); self.end_headers()
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self.send_json(200, {"status":"ok","service":"byteforge-local","database":DB_BACKEND})
        elif parsed.path in ("/api/products", "/api/inventory/products"):
            query = parse_qs(parsed.query).get("q", [""])[0]
            products = inventory_products(query)
            if parsed.path == "/api/inventory/products": self.send_json(200, {"products":products,"count":len(products)})
            else: self.send_json(200, {"products":products})
        elif parsed.path.startswith("/api/products/"):
            product = next((p for p in inventory_products() if p["id"] == parsed.path.rsplit("/", 1)[-1]), None)
            self.send_json(200 if product else 404, product or {"error":"Product not found."})
        elif parsed.path == "/api/orders":
            with DB_LOCK, connect() as db:
                rows = db.execute("SELECT id,confirmation,total_cents,status,created_at FROM orders ORDER BY created_at DESC").fetchall()
            self.send_json(200, {"orders":[dict(r, total=money(r["total_cents"])) for r in rows]})
        elif parsed.path.startswith("/api/orders/"):
            confirmation = parsed.path.rsplit("/", 1)[-1]
            with DB_LOCK, connect() as db:
                row = db.execute("SELECT * FROM orders WHERE confirmation=?", (confirmation,)).fetchone()
                items = db.execute("SELECT product_name,unit_price_cents,quantity,line_total_cents FROM order_items WHERE order_id=?", (row["id"],)).fetchall() if row else []
            self.send_json(200 if row else 404, {"order":dict(row),"items":[dict(i) for i in items]} if row else {"error":"Order not found."})
        elif parsed.path == "/":
            path = ROOT / "web" / "index.html"
            data=path.read_bytes(); self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
        elif parsed.path.startswith("/web/"):
            path=(ROOT / parsed.path.lstrip("/")).resolve()
            if ROOT not in path.parents or not path.is_file(): self.send_error(404); return
            types={".css":"text/css; charset=utf-8",".js":"text/javascript; charset=utf-8",".svg":"image/svg+xml"}
            data=path.read_bytes(); self.send_response(200); self.send_header("Content-Type",types.get(path.suffix,"application/octet-stream")); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
        else: self.send_json(404, {"error":"Endpoint not found."})
    def do_POST(self):
        if urlparse(self.path).path not in ("/api/orders", "/api/orders/process"):
            self.send_json(404,{"error":"Endpoint not found."}); return
        try:
            length=int(self.headers.get("Content-Length","0"))
            if length > 100_000: raise ValueError("Order request is too large.")
            payload=json.loads(self.rfile.read(length))
            result=process_order(payload); self.send_json(201,result)
        except ValueError as e: self.send_json(400,{"error":str(e)})
        except json.JSONDecodeError: self.send_json(400,{"error":"Request body must be valid JSON."})
        except Exception as e: self.send_json(500,{"error":"Order could not be processed. Please retry.","detail":str(e)})


def main():
    initialize()
    print(f"ByteForge ready at http://127.0.0.1:8000  (database: {DB_BACKEND})")
    print("Inventory API: /api/inventory/products   Order API: POST /api/orders   Admin view: /api/orders")
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", 8000))), Handler).serve_forever()

if __name__ == "__main__": main()
