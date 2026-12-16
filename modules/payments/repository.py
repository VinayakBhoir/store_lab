"""Read queries for the payments module."""
from core import db

KINDS = {
    "customer": dict(title="Customer receipts", table="receipts", key="receipt_id", no="receipt_no",
                     source="RECEIPT", target="SALE", prefix="RCP", invoices="sales", invoice_key="sale_id"),
    "supplier": dict(title="Supplier payments", table="supplier_payments", key="payment_id", no="payment_no",
                     source="SUPPLIER_PAYMENT", target="PURCHASE_INVOICE", prefix="PAY",
                     invoices="purchase_invoices", invoice_key="purchase_invoice_id"),
}

# paid counts only POSTED payments; supplier returns (debit notes) reduce what we owe
INVOICES = {
    "customer": """
SELECT s.sale_id AS id, s.invoice_no AS number, s.customer_name_snapshot AS party, s.customer_id AS party_id,
 s.grand_total_paise - (SELECT COALESCE(SUM(total_refund_paise),0) FROM sale_returns x
  WHERE x.original_sale_id=s.sale_id AND x.status='COMPLETED') AS total, s.payment_status AS stored,
 (SELECT COALESCE(SUM(a.allocated_paise),0) FROM payment_allocations a
  JOIN receipts r ON r.receipt_id=a.source_id AND r.status='POSTED'
  WHERE a.target_type='SALE' AND a.target_id=s.sale_id)
 - (SELECT COALESCE(SUM(f.amount_paise),0) FROM refunds f JOIN sale_returns x USING(sale_return_id)
  WHERE x.original_sale_id=s.sale_id AND f.status='POSTED') AS paid
FROM sales s WHERE s.status<>'CANCELLED'
""",
    "supplier": """
SELECT i.purchase_invoice_id AS id, i.supplier_invoice_no AS number, s.supplier_name AS party,
 i.supplier_id AS party_id, i.payment_status AS stored,
 i.grand_total_paise - (SELECT COALESCE(SUM(total_paise),0) FROM purchase_returns pr
  WHERE pr.purchase_invoice_id=i.purchase_invoice_id AND pr.status='POSTED') AS total,
 (SELECT COALESCE(SUM(a.allocated_paise),0) FROM payment_allocations a
  JOIN supplier_payments p ON p.payment_id=a.source_id AND p.status='POSTED'
  WHERE a.target_type='PURCHASE_INVOICE' AND a.target_id=i.purchase_invoice_id) AS paid
FROM purchase_invoices i JOIN suppliers s USING(supplier_id) WHERE i.status='POSTED'
""",
}


def status_of(total, paid):
    return "PAID" if paid >= total else "PARTIALLY_PAID" if paid > 0 else "UNPAID"


def invoices(conn, kind):
    """`conn` can be the normal connection or an open transaction."""
    return [dict(r, due=r["total"] - r["paid"], expected=status_of(r["total"], r["paid"]))
            for r in conn.execute(INVOICES[kind])]


def payment_sections():
    conn = db.get_db()
    sections = []
    for kind, k in KINDS.items():
        history = conn.execute(
            f"SELECT p.{k['key']} AS id, p.{k['no']} AS number, m.method_name, p.amount_paise, p.reference_no, "
            f"p.status FROM {k['table']} p JOIN payment_methods m USING(payment_method_id) "
            "ORDER BY p.created_at DESC LIMIT 50").fetchall()
        sections.append((kind, k["title"], invoices(conn, kind), history))
    return sections


def active_methods():
    return db.get_db().execute(
        "SELECT payment_method_id, method_name FROM payment_methods WHERE is_active=1").fetchall()