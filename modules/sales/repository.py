
"""Read queries for the sales module."""

from core import db


def search_sales(q, status):
    return db.get_db().execute(
        """
        SELECT *
        FROM sales
        WHERE (invoice_no || ' ' || customer_name_snapshot) LIKE ?
        AND (?='' OR status=?)
        ORDER BY created_at DESC
        """,
        (f"%{q}%", status, status)
    ).fetchall()


def customer_options():
    return db.get_db().execute(
        """
        SELECT customer_id, customer_name
        FROM customers
        ORDER BY 2
        """
    ).fetchall()


def payment_methods():
    return db.get_db().execute(
        """
        SELECT payment_method_id, method_name
        FROM payment_methods
        WHERE is_active=1
        """
    ).fetchall()


def variant_options():
    return db.get_db().execute(
        """
        SELECT v.variant_id, v.sku, p.product_name
        FROM product_variants v
        JOIN products p USING(product_id)
        ORDER BY v.sku
        """
    ).fetchall()


def get_sale(sid):
    return db.get_db().execute(
        "SELECT * FROM sales WHERE sale_id=?",
        (sid,)
    ).fetchone()


def sale_items(sid):
    return db.get_db().execute(
        "SELECT * FROM sale_items WHERE sale_id=?",
        (sid,)
    ).fetchall()


def sale_payments(sid):
    return db.get_db().execute(
        """
        SELECT r.receipt_no, m.method_name, a.allocated_paise, r.status
        FROM payment_allocations a
        JOIN receipts r ON r.receipt_id=a.source_id
        JOIN payment_methods m USING(payment_method_id)
        WHERE a.target_type='SALE' AND a.target_id=?
        """,
        (sid,)
    ).fetchall()
