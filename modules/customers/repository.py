"""Read queries for the customers module."""
from core import db


def search_customers(q, status, kind):
    return db.get_db().execute(
        "SELECT * FROM customers WHERE (COALESCE(customer_name,'') || ' ' || COALESCE(customer_code,'') || ' ' "
        "|| COALESCE(phone,'')) LIKE ? AND (?='' OR status=?) AND (?='' OR customer_type=?) ORDER BY customer_name",
        (f"%{q}%", status, status, kind, kind)).fetchall()


def get_customer(cid):
    return db.get_db().execute("SELECT * FROM customers WHERE customer_id=?", (cid,)).fetchone()


def _by_customer(sql, cid):
    return db.get_db().execute(sql, (cid,)).fetchall()


def customer_history(cid):
    q = lambda sql: _by_customer(sql, cid)
    return {
        "Sales (totals in paise)": q("SELECT invoice_no, sale_date, grand_total_paise, payment_status, status FROM sales WHERE customer_id=? ORDER BY sale_date DESC"),
        "Returns (refunds in paise)": q("SELECT credit_note_no, return_date, total_refund_paise, status FROM sale_returns WHERE customer_id=? ORDER BY return_date DESC"),
        "Receipts (amounts in paise)": q("SELECT receipt_no, receipt_date, amount_paise, status FROM receipts WHERE customer_id=? ORDER BY receipt_date DESC"),
    }


def addresses_of(cid):
    # New schema: party_addresses has a real customer_id column (no party_type/party_id).
    return _by_customer("SELECT * FROM party_addresses WHERE customer_id=?", cid)