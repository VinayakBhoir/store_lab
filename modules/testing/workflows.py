"""Runs purchase, sales and return workflows through the app's own routes,
against a throwaway database built from schema.sql."""
import os
import shutil
import tempfile
import threading

import config
from core import db, oplog


def run_workflows(app):
    results, errors = [], []
    folder = tempfile.mkdtemp()
    saved = config.DB_PATH, oplog.LOG_PATH
    config.DB_PATH = os.path.join(folder, "workflow.db")
    oplog.LOG_PATH = os.path.join(folder, "workflow_log.db")

    def target():  # a new thread gets its own database connection
        try:
            _steps(app, results)
        except Exception as exc:  # report it on the page instead of losing it
            errors.append(f"{type(exc).__name__}: {exc}")

    try:
        worker = threading.Thread(target=target)
        worker.start()
        worker.join()
    finally:
        config.DB_PATH, oplog.LOG_PATH = saved
        shutil.rmtree(folder, ignore_errors=True)
    if errors:
        results.append(("Run stopped early", "All steps complete", errors[0], False))
    return results


def _steps(app, results):
    with app.app_context():
        db.import_schema()
    client = app.test_client()

    def one(sql, *args):
        conn = db.connect()
        try:
            row = conn.execute(sql, args).fetchone()
            if row is None:
                raise ValueError("an earlier step did not create the expected record")
            return row[0]
        finally:
            conn.close()

    def post(url, data):
        client.post(url, data=data)
        with client.session_transaction() as session:
            return [m for c, m in session.pop("_flashes", []) if c == "error"]

    def step(name, url, data, sql, expected, *args):
        problems = post(url, data)
        actual = one(sql, *args)
        passed = actual == expected and not problems
        results.append((name, expected, problems[0] if problems else actual, passed))

    post("/module/products/seed", {})
    post("/module/sales/seed", {})
    step("Create supplier", "/module/suppliers",
         {"supplier_name": "Flow Supplier", "supplier_code": "FS1", "state_code": "27"},
         "SELECT COUNT(*) FROM suppliers", 1)
    step("Create customer", "/module/customers",
         {"customer_name": "Flow Customer", "customer_code": "FC1", "state_code": "27",
          "credit_enabled": "on", "credit_limit": "5000"},
         "SELECT COUNT(*) FROM customers", 1)
    for count, (sku, mrp, price) in enumerate([("A1", "150", "118"), ("B1", "300", "236")], 1):
        step(f"Create product {sku}", "/module/products/new",
             {"product_name": f"Product {sku}", "category_id": "c-gen", "sku": sku,
              "unit_id": "u-pcs", "mrp": mrp, "price": price},
             "SELECT COUNT(*) FROM product_variants", count)
    a, b = (one("SELECT variant_id FROM product_variants WHERE sku=?", s) for s in ("A1", "B1"))
    stock = "SELECT saleable_qty FROM stock_balances WHERE variant_id=?"

    # purchase workflow
    status = "SELECT status FROM purchase_orders"
    step("Create purchase order", "/module/purchases",
         {"supplier_id": one("SELECT supplier_id FROM suppliers"), "variant": [a, b],
          "qty": ["10", "10"], "cost": ["60", "100"]}, status, "DRAFT")
    po = one("SELECT po_id FROM purchase_orders")
    base = f"/module/purchases/{po}"
    item_a, item_b = (one("SELECT po_item_id FROM purchase_order_items WHERE variant_id=?", v) for v in (a, b))
    step("Confirm order", f"{base}/confirm", {}, status, "ORDERED")

    def invoice(number, total):
        grn = one("SELECT grn_id FROM goods_receipts ORDER BY created_at DESC")
        step(f"Record invoice {number} (paise)", f"{base}/invoice",
             {"grn_id": grn, "invoice_no": number, f"gst_{a}": "18", f"gst_{b}": "18"},
             "SELECT grand_total_paise FROM purchase_invoices WHERE supplier_invoice_no=?", total, number)
        return one("SELECT purchase_invoice_id FROM purchase_invoices WHERE supplier_invoice_no=?", number)

    step("Partial receipt", f"{base}/receive", {f"recv_{item_a}": "6"}, status, "PARTIALLY_RECEIVED")
    first = invoice("F-1", 42480)
    step("Receive the rest", f"{base}/receive",
         {f"recv_{item_a}": "4", f"recv_{item_b}": "10"}, status, "RECEIVED")
    second = invoice("F-2", 146320)
    line = one("SELECT purchase_item_id FROM purchase_invoice_items "
               "WHERE purchase_invoice_id=? AND variant_id=?", second, b)
    step("Return 1 B1 to supplier (stock)", f"{base}/return",
         {"invoice_id": second, "reason": "Faulty", f"ret_{line}": "1"}, stock, 9, b)
    for inv, amount in ((first, "424.80"), (second, "1345.20")):
        step(f"Pay supplier {amount}", "/module/payments/supplier",
             {"invoice_id": inv, "method": "pm-CASH", "amount": amount},
             "SELECT payment_status FROM purchase_invoices WHERE purchase_invoice_id=?", "PAID", inv)

    # sales workflow
    customer = one("SELECT customer_id FROM customers")
    step("Part-paid sale (total in paise)", "/module/sales",
         {"customer_id": customer, "pricing_mode": "GST_INCLUSIVE", "key": "flow-1",
          "variant": [a, b], "qty": ["2", "1"], "price": ["", ""], "disc": ["", ""],
          "gst": ["18", "18"], "method": "pm-CASH", "paid": "200"},
         "SELECT grand_total_paise FROM sales", 47200)
    sale = one("SELECT sale_id FROM sales")
    paid_status = "SELECT payment_status FROM sales"
    step("Collect balance", "/module/payments/customer",
         {"invoice_id": sale, "method": "pm-CASH", "amount": "272"}, paid_status, "PAID")

    # return and refund workflow
    sale_item = one("SELECT sale_item_id FROM sale_items WHERE variant_id=?", a)
    step("Return 1 A1 (refund in paise)", "/module/returns/create",
         {"sale_id": sale, "reason": "Changed mind", f"qty_{sale_item}": "1",
          f"cond_{sale_item}": "SALEABLE", "method": "pm-CASH"},
         "SELECT COALESCE(SUM(amount_paise),0) FROM refunds", 11800)
    step("Final stock A1", "/module/products/seed", {}, stock, 9, a)
    step("Final stock B1", "/module/products/seed", {}, stock, 8, b)

    # a failure that must leave nothing behind
    problems = post("/module/sales", {"pricing_mode": "GST_INCLUSIVE", "key": "flow-2", "variant": [a],
                    "qty": ["999"], "price": [""], "disc": [""], "gst": ["18"], "method": "pm-CASH"})
    count = one("SELECT COUNT(*) FROM sales")
    results.append(("Overselling is rejected", "Error, still 1 sale",
                    f"{'Error' if problems else 'No error'}, {count} sale(s)", bool(problems) and count == 1))

    with app.app_context():
        # Imported here (as in the original) so this file never loads the testing service at import time.
        from modules.testing.service import run_checks
        failed = [name for name, rows in run_checks() if rows]
    results.append(("Integrity checks", "All pass", ", ".join(failed) or "All pass", not failed))