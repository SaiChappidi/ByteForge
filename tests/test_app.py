import json
import os
import tempfile
import unittest
from pathlib import Path

TEMP_DB = tempfile.TemporaryDirectory()
os.environ["BYTEFORGE_DB"] = str(Path(TEMP_DB.name) / "test.sqlite3")
os.environ["BYTEFORGE_DB_TYPE"] = "sqlite"
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run as app


class StorefrontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.initialize()

    def setUp(self):
        with app.connect() as db:
            db.execute("DELETE FROM order_items")
            db.execute("DELETE FROM orders")
            db.execute("UPDATE products SET quantity=CASE id WHEN 'rtx-5090' THEN 3 WHEN 'forge-pc' THEN 7 WHEN 'ram-ddr5' THEN 22 WHEN 'intel-processor' THEN 12 ELSE 14 END")

    def payload(self, items=None):
        return {"customer":{"name":"Test Builder","email":"test@example.com","phone":"555-555-0100"},
                "shipping":{"address":"1 Test Way","city":"Columbus","region":"OH","postalCode":"43210"},
                "payment":{"method":"card","last4":"4242"},
                "items":items if items is not None else [{"productId":"ram-ddr5","quantity":2}]}

    def test_seed_has_five_catalog_items(self):
        products = app.inventory_products()
        self.assertEqual(len(products), 5)
        self.assertEqual({p["id"] for p in products}, {"ram-ddr5","forge-pc","rtx-5090","intel-processor","arctic-cooler"})

    def tearDown(self):
        import gc
        gc.collect()

    def test_lookup_by_name_and_id_data(self):
        self.assertEqual(len(app.inventory_products("270K")), 1)
        ram = next(p for p in app.inventory_products() if p["id"] == "ram-ddr5")
        self.assertEqual(ram["priceCents"], 24499)

    def test_seed_items_include_listing_images_and_source_links(self):
        for product in app.inventory_products():
            self.assertTrue(product["imageUrl"].startswith("https://"))
            self.assertTrue(product["sourceUrl"].startswith("https://www.amazon.com/dp/"))

    def test_success_persists_order_items_and_reduces_stock(self):
        before = next(p["quantity"] for p in app.inventory_products() if p["id"] == "ram-ddr5")
        result = app.process_order(self.payload())
        with app.connect() as db:
            order = db.execute("SELECT * FROM orders WHERE id=?", (result["id"],)).fetchone()
            item = db.execute("SELECT * FROM order_items WHERE order_id=?", (result["id"],)).fetchone()
        after = next(p["quantity"] for p in app.inventory_products() if p["id"] == "ram-ddr5")
        self.assertEqual(after, before-2)
        self.assertEqual(order["confirmation"], result["confirmation"])
        self.assertEqual(item["quantity"], 2)
        self.assertEqual(order["payment_reference"], result["paymentReference"])
        self.assertNotIn("4242", order["payment_reference"])
        self.assertEqual(result["subtotalCents"], 48998)

    def test_insufficient_stock_rejects_without_any_partial_update(self):
        before = {p["id"]:p["quantity"] for p in app.inventory_products()}
        with self.assertRaisesRegex(ValueError, "Only 3"):
            app.process_order(self.payload([{"productId":"ram-ddr5","quantity":1},{"productId":"rtx-5090","quantity":4}]))
        after = {p["id"]:p["quantity"] for p in app.inventory_products()}
        self.assertEqual(after, before)
        with app.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)

    def test_invalid_customer_is_rejected(self):
        data = self.payload(); data["customer"]["email"] = "not-an-email"
        with self.assertRaisesRegex(ValueError, "valid email"):
            app.process_order(data)

    def test_empty_order_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "cart is empty"):
            app.process_order(self.payload([]))

    def test_duplicate_lines_are_aggregated_before_stock_check(self):
        data = self.payload([{"productId":"rtx-5090","quantity":2},{"productId":"rtx-5090","quantity":2}])
        with self.assertRaisesRegex(ValueError, "Only 3"):
            app.process_order(data)
        self.assertEqual(next(p["quantity"] for p in app.inventory_products() if p["id"]=="rtx-5090"),3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
