"""Read queries for the suppliers module."""
from core import db





def search_suppliers(q, status):
    return db.get_db().execute(
        "SELECT * FROM suppliers WHERE (COALESCE(supplier_name,'') || ' ' || COALESCE(supplier_code,'') || ' ' "
        "|| COALESCE(phone,'')) LIKE ? AND (?='' OR status=?) ORDER BY supplier_name",
        (f"%{q}%", status, status)).fetchall()


def get_supplier(sid):
    return db.get_db().execute("SELECT * FROM suppliers WHERE supplier_id=?", (sid,)).fetchone()


def _by_supplier(sql, sid):
    return db.get_db().execute(sql, (sid,)).fetchall()


def supplier_history(sid):
    q = lambda sql: _by_supplier(sql, sid)
    return {
        "Purchase orders": q("SELECT po_number, order_date, status FROM purchase_orders WHERE supplier_id=? ORDER BY order_date DESC"),
        "Goods receipts": q("SELECT grn_number, received_date, status FROM goods_receipts WHERE supplier_id=? ORDER BY received_date DESC"),
        "Purchase invoices (totals in paise)": q("SELECT supplier_invoice_no, invoice_date, grand_total_paise, payment_status, status FROM purchase_invoices WHERE supplier_id=? ORDER BY invoice_date DESC"),
        "Payments (amounts in paise)": q("SELECT payment_no, payment_date, amount_paise, status FROM supplier_payments WHERE supplier_id=? ORDER BY payment_date DESC"),
    }


def addresses_of(sid):
    # New schema: party_addresses has a real supplier_id column (no party_type/party_id).
    return _by_supplier("SELECT * FROM party_addresses WHERE supplier_id=?", sid)


def mappings_of(sid):
    return _by_supplier("SELECT m.*, v.sku FROM supplier_variant_mappings m JOIN product_variants v USING(variant_id) WHERE m.supplier_id=?", sid)


def variant_options():
    return db.get_db().execute(
        "SELECT v.variant_id, v.sku, p.product_name FROM product_variants v "
        "JOIN products p USING(product_id) ORDER BY v.sku").fetchall()
