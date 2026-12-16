from flask import Blueprint, abort, redirect, render_template, request, url_for

from core import db
from products_old import field, new_id, now, require
from purchases_old import doc_no, insert, num
from sales_old import run

bp = Blueprint("payments", __name__, url_prefix="/module/payments")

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
    return [dict(r, due=r["total"] - r["paid"], expected=status_of(r["total"], r["paid"]))
            for r in conn.execute(INVOICES[kind])]


def refresh(tx, kind, invoice_id):
    k = KINDS[kind]
    for x in invoices(tx, kind):
        if x["id"] == invoice_id:
            tx.execute(f"UPDATE {k['invoices']} SET payment_status=?, updated_at=? WHERE {k['invoice_key']}=?",
                       (x["expected"], now(), invoice_id))


def pay(tx, f, raw, kind):
    k = KINDS[kind]
    require(f, raw, "invoice_id", "method", "amount")
    target = field(f, "invoice_id")
    invoice = next((x for x in invoices(tx, kind) if x["id"] == target), None)
    amount = num(f, "amount", "Amount", raw, 100)
    if not raw:
        if not invoice:
            raise ValueError("Invoice not found or cancelled")
        if amount > invoice["due"]:
            raise ValueError(f"Payment is more than the balance of {invoice['due']} paise")
        if not tx.execute("SELECT 1 FROM payment_methods WHERE payment_method_id=? AND is_active=1",
                          (field(f, "method"),)).fetchone():
            raise ValueError("Choose an active payment method")
    pid, stamp = new_id(), now()
    insert(tx, k["table"], pid, doc_no(k["prefix"]), invoice["party_id"] if invoice else None, stamp[:10],
           field(f, "method"), amount, field(f, "reference"), "POSTED", "lab", stamp)
    insert(tx, "payment_allocations", new_id(), k["source"], pid, k["target"], target, amount, stamp)
    refresh(tx, kind, target)


def reverse(tx, f, raw, kind, pid):
    k = KINDS[kind]
    row = tx.execute(f"SELECT status FROM {k['table']} WHERE {k['key']}=?", (pid,)).fetchone()
    if not row:
        raise ValueError("Payment not found")
    if not raw and row["status"] != "POSTED":
        raise ValueError("This payment is already reversed")
    if not raw and kind == "customer" and tx.execute(
            "SELECT 1 FROM payment_allocations a JOIN sale_returns x ON x.original_sale_id=a.target_id "
            "JOIN refunds f USING(sale_return_id) WHERE a.source_type='RECEIPT' AND a.source_id=? "
            "AND f.status='POSTED'", (pid,)).fetchone():
        raise ValueError("Reverse the refunds on this sale first")
    tx.execute(f"UPDATE {k['table']} SET status='REVERSED' WHERE {k['key']}=?", (pid,))
    for a in tx.execute("SELECT target_id FROM payment_allocations WHERE source_type=? AND source_id=?",
                        (k["source"], pid)).fetchall():
        refresh(tx, kind, a["target_id"])


@bp.route("")
def index():
    conn = db.get_db()
    sections = []
    for kind, k in KINDS.items():
        history = conn.execute(
            f"SELECT p.{k['key']} AS id, p.{k['no']} AS number, m.method_name, p.amount_paise, p.reference_no, "
            f"p.status FROM {k['table']} p JOIN payment_methods m USING(payment_method_id) "
            "ORDER BY p.created_at DESC LIMIT 50").fetchall()
        sections.append((kind, k["title"], invoices(conn, kind), history))
    methods = conn.execute("SELECT payment_method_id, method_name FROM payment_methods WHERE is_active=1").fetchall()
    return render_template("payments.html", sections=sections, methods=methods)


@bp.post("/<kind>")
def create(kind):
    if kind not in KINDS:
        abort(404)
    run(f"Record {kind} payment", lambda tx, f, raw: pay(tx, f, raw, kind))
    return redirect(url_for(".index"))


@bp.post("/<kind>/<pid>/reverse")
def undo(kind, pid):
    if kind not in KINDS:
        abort(404)
    run(f"Reverse {kind} payment", lambda tx, f, raw: reverse(tx, f, raw, kind, pid))
    return redirect(url_for(".index"))
