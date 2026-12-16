"""Read queries for the returns module."""
from core import db

ITEMS = """
SELECT i.*,
 (SELECT COALESCE(SUM(r.qty),0) FROM sale_return_items r JOIN sale_returns h USING(sale_return_id)
  WHERE r.original_sale_item_id=i.sale_item_id AND h.status='COMPLETED') AS returned
FROM sale_items i WHERE i.sale_id=?
"""


def open_sales():
    return db.get_db().execute(
        "SELECT sale_id, invoice_no, customer_name_snapshot, status FROM sales "
        "WHERE status<>'CANCELLED' ORDER BY created_at DESC").fetchall()


def sale_items(sid):
    return db.get_db().execute(ITEMS, (sid,)).fetchall()


def recent_returns():
    return db.get_db().execute(
        "SELECT r.*, s.invoice_no FROM sale_returns r JOIN sales s ON s.sale_id=r.original_sale_id "
        "ORDER BY r.created_at DESC LIMIT 50").fetchall()


def recent_refunds():
    return db.get_db().execute(
        "SELECT f.*, r.credit_note_no FROM refunds f JOIN sale_returns r USING(sale_return_id) "
        "ORDER BY f.created_at DESC LIMIT 50").fetchall()


def active_methods():
    return db.get_db().execute(
        "SELECT payment_method_id, method_name FROM payment_methods WHERE is_active=1").fetchall()