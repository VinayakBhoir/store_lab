"""Read queries for the purchases module."""
from core import db

WATCH = ("purchase_orders", "purchase_order_items", "goods_receipts", "goods_receipt_items",
         "purchase_invoices", "purchase_invoice_items", "purchase_returns",
         "purchase_return_items", "stock_movements", "tax_transactions")

LINES = """
SELECT i.*, v.sku, p.product_name,
 (SELECT COALESCE(SUM(g.received_qty),0) FROM goods_receipt_items g JOIN goods_receipts r USING(grn_id)
  WHERE r.po_id=i.po_id AND g.variant_id=i.variant_id AND r.status='POSTED') AS received
FROM purchase_order_items i JOIN product_variants v USING(variant_id) JOIN products p USING(product_id)
WHERE i.po_id=?
"""


def snapshot():
    conn = db.get_db()
    out = {f"{t} rows": conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in WATCH}
    for r in conn.execute("SELECT po_number, status FROM purchase_orders"):
        out[f"{r[0]} status"] = r[1]
    for r in conn.execute("SELECT v.sku, b.saleable_qty FROM stock_balances b JOIN product_variants v USING(variant_id)"):
        out[f"{r[0]} stock"] = r[1]
    return out


def search_orders(status):
    return db.get_db().execute(
        "SELECT o.*, s.supplier_name, (SELECT COALESCE(SUM(ordered_qty*expected_unit_cost_paise),0) "
        "FROM purchase_order_items i WHERE i.po_id=o.po_id) AS total FROM purchase_orders o "
        "JOIN suppliers s USING(supplier_id) WHERE ?='' OR o.status=? ORDER BY o.created_at DESC",
        (status, status)).fetchall()


def active_suppliers():
    return db.get_db().execute(
        "SELECT supplier_id, supplier_name FROM suppliers WHERE status='ACTIVE' ORDER BY 2").fetchall()


def variant_options():
    return db.get_db().execute(
        "SELECT v.variant_id, v.sku, p.product_name FROM product_variants v "
        "JOIN products p USING(product_id) ORDER BY v.sku").fetchall()


def get_order_with_supplier(pid):
    return db.get_db().execute(
        "SELECT o.*, s.supplier_name FROM purchase_orders o JOIN suppliers s USING(supplier_id) "
        "WHERE po_id=?", (pid,)).fetchone()


def get_order(pid):
    return db.get_db().execute("SELECT * FROM purchase_orders WHERE po_id=?", (pid,)).fetchone()


def order_lines(pid):
    return db.get_db().execute(LINES, (pid,)).fetchall()


def order_documents(pid):
    """Returns (receipts, invoices) for one order, each with its child rows."""
    conn = db.get_db()
    q = lambda sql, key: conn.execute(sql, (key,)).fetchall()
    receipts = [(g, q("SELECT g.*, v.sku FROM goods_receipt_items g JOIN product_variants v USING(variant_id) WHERE grn_id=?", g["grn_id"]),
                 q("SELECT * FROM purchase_invoices WHERE grn_id=?", g["grn_id"]))
                for g in q("SELECT * FROM goods_receipts WHERE po_id=? ORDER BY created_at", pid)]
    invoices = [(i, q("SELECT * FROM purchase_invoice_items WHERE purchase_invoice_id=?", i["purchase_invoice_id"]),
                 q("SELECT * FROM purchase_returns WHERE purchase_invoice_id=?", i["purchase_invoice_id"]))
                for _, _, found in receipts for i in found]
    return receipts, invoices