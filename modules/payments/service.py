"""Write operations for customer receipts and supplier payments.

`refresh` and `invoices` are also used by purchases and sales.
"""
from core.utils import doc_no, field, insert, new_id, now, num, require
from modules.payments.repository import KINDS, invoices, status_of  # re-exported for other modules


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