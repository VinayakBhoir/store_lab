"""Write operations for purchase orders, receipts, invoices and returns.

Each function receives an open transaction (`tx`), the submitted form (`f`)
and the `raw` flag (True when the lab form asks to skip app-level checks).
"""
from datetime import datetime

from core.utils import doc_no, field, insert, new_id, now, num, require
from modules.inventory.service import post_movement
from modules.purchases.repository import LINES


def doc_no(prefix):
    return f"{prefix}-{datetime.now():%y%m%d%H%M%S%f}"


def num(f, key, label, raw, scale=1):
    value = numeric(number(field(f, key) or "0", raw, scale), label)
    return value


def insert(tx, table, *values):
    tx.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(values))})", values)


def create_order(tx, f, raw):
    require(f, raw, "supplier_id")
    pid, stamp, seen = new_id(), now(), set()
    insert(tx, "purchase_orders", pid, field(f, "po_number") or doc_no("PO"), field(f, "supplier_id"),
           stamp[:10], field(f, "expected_date"), "DRAFT", field(f, "notes"), "lab", stamp, stamp)
    for vid, qty, cost in zip(f.getlist("variant"), f.getlist("qty"), f.getlist("cost")):
        if not vid:
            continue
        if not raw and vid in seen:
            raise ValueError("Add each product only once per order")
        seen.add(vid)
        line = {"qty": qty, "cost": cost}
        if not raw and not (qty.strip() and cost.strip()):
            raise ValueError("Each line needs a quantity and a price")
        insert(tx, "purchase_order_items", new_id(), pid, vid,
               num(line, "qty", "Quantity", raw), num(line, "cost", "Price", raw, 100))
    if not seen and not raw:
        raise ValueError("Add at least one product")
    return pid


def set_status(tx, pid, status):
    tx.execute("UPDATE purchase_orders SET status=?, updated_at=? WHERE po_id=?", (status, now(), pid))


def receive(tx, f, raw, order):
    if not raw and order["status"] not in ("ORDERED", "PARTIALLY_RECEIVED"):
        raise ValueError("Only confirmed orders with stock outstanding can be received")
    grn, stamp, count = new_id(), now(), 0
    insert(tx, "goods_receipts", grn, doc_no("GRN"), order["po_id"], order["supplier_id"], stamp[:10],
           "POSTED", field(f, "notes"), "lab", stamp, stamp)
    for line in tx.execute(LINES, (order["po_id"],)).fetchall():
        key = line["po_item_id"]
        qty = num(f, f"recv_{key}", "Received quantity", raw)
        bad = num(f, f"rej_{key}", "Rejected quantity", raw)
        if not qty and not bad:
            continue
        if not raw and (qty < 0 or bad < 0 or qty > line["ordered_qty"] - line["received"]):
            raise ValueError(f"{line['sku']}: quantity is negative or more than outstanding")
        if not raw and bad and not field(f, "notes"):
            raise ValueError("Enter a note explaining the rejection")
        insert(tx, "goods_receipt_items", new_id(), grn, line["variant_id"], qty, bad,
               field(f, "notes") if bad else None)
        if qty:
            post_movement(tx, line["variant_id"], "PURCHASE_RECEIPT", "SALEABLE", 1, qty,
                          line["expected_unit_cost_paise"], "GOODS_RECEIPT", grn, "Goods received", raw)
        count += 1
    if not count:
        raise ValueError("Enter at least one quantity")
    lines = tx.execute(LINES, (order["po_id"],)).fetchall()
    if all(x["received"] >= x["ordered_qty"] for x in lines):
        set_status(tx, order["po_id"], "RECEIVED")
    elif any(x["received"] > 0 for x in lines):
        set_status(tx, order["po_id"], "PARTIALLY_RECEIVED")


def split_tax(tx, supplier_id, tax):
    store = tx.execute("SELECT state_code FROM store_profiles").fetchone()
    supplier = tx.execute("SELECT state_code, gstin FROM suppliers WHERE supplier_id=?", (supplier_id,)).fetchone()
    home = store[0] if store else "27"
    if supplier["state_code"] == home:
        return (tax // 2, tax - tax // 2, 0), supplier["gstin"], home
    return (0, 0, tax), supplier["gstin"], home


def invoice(tx, f, raw, order):
    require(f, raw, "grn_id", "invoice_no")
    grn = field(f, "grn_id")
    if not raw and tx.execute("SELECT 1 FROM purchase_invoices WHERE grn_id=? AND status='POSTED'", (grn,)).fetchone():
        raise ValueError("This receipt has already been invoiced")
    inv, stamp = new_id(), now()
    lines = tx.execute(
        "SELECT g.variant_id, g.received_qty AS qty, i.expected_unit_cost_paise AS cost, p.product_name, h.hsn_code, v.sku "
        "FROM goods_receipt_items g JOIN goods_receipts r USING(grn_id) "
        "JOIN purchase_order_items i ON i.po_id=r.po_id AND i.variant_id=g.variant_id "
        "JOIN product_variants v ON v.variant_id=g.variant_id JOIN products p USING(product_id) "
        "LEFT JOIN hsn_codes h USING(hsn_id) WHERE g.grn_id=? AND g.received_qty>0 AND r.po_id=?",
        (grn, order["po_id"])).fetchall()
    if not lines:
        raise ValueError("Nothing to invoice on this receipt")
    items, sub, total_tax = [], 0, 0
    for x in lines:
        rate = num(f, f"gst_{x['variant_id']}", "GST rate", raw, 100)
        taxable = round(x["qty"] * x["cost"])
        tax = round(taxable * rate / 10000)
        parts, gstin, place = split_tax(tx, order["supplier_id"], tax)
        items.append((x, rate, taxable, parts, gstin, place))
        sub, total_tax = sub + taxable, total_tax + tax
    insert(tx, "purchase_invoices", inv, field(f, "invoice_no"), order["supplier_id"], grn, stamp[:10],
           sub, 0, total_tax, 0, sub + total_tax, "UNPAID", "POSTED", "lab", stamp, stamp)
    for x, rate, taxable, parts, gstin, place in items:
        insert(tx, "purchase_invoice_items", new_id(), inv, x["variant_id"], x["product_name"], x["hsn_code"],
               x["qty"], x["cost"], 0, taxable, rate, *parts, 1)
        insert(tx, "tax_transactions", new_id(), "INPUT", "PURCHASE_INVOICE", inv, stamp[:10], gstin, place,
               x["hsn_code"], taxable, *parts, 1, stamp)


def give_back(tx, f, raw, order):
    require(f, raw, "invoice_id", "reason")
    inv, ret, stamp, total = field(f, "invoice_id"), new_id(), now(), 0
    rows = tx.execute("SELECT * FROM purchase_invoice_items WHERE purchase_invoice_id=?", (inv,)).fetchall()
    chosen = []
    for x in rows:
        qty = num(f, f"ret_{x['purchase_item_id']}", "Return quantity", raw)
        if not qty:
            continue
        done = tx.execute("SELECT COALESCE(SUM(i.qty),0) FROM purchase_return_items i JOIN purchase_returns r "
                          "USING(purchase_return_id) WHERE r.purchase_invoice_id=? AND i.variant_id=? "
                          "AND r.status='POSTED'", (inv, x["variant_id"])).fetchone()[0]
        if not raw and (qty < 0 or qty > x["qty"] - done):
            raise ValueError(f"Only {x['qty'] - done} can still be returned")
        tax = round((x["cgst_paise"] + x["sgst_paise"] + x["igst_paise"]) * qty / x["qty"])
        chosen.append((x, qty, tax))
        total += round(qty * x["unit_cost_paise"]) + tax
    if not chosen:
        raise ValueError("Enter a return quantity")
    # LEGACY: payments is not migrated yet. Imported here to avoid a circular import.
    # When payments is migrated, change to: from modules.payments.service import refresh
    # Imported here to avoid a circular import through the package __init__ files.
    from modules.payments.service import refresh
    insert(tx, "purchase_returns", ret, doc_no("DN"), inv, order["supplier_id"], stamp[:10], total,
           field(f, "reason"), "POSTED", "lab", stamp)
    for x, qty, tax in chosen:
        insert(tx, "purchase_return_items", new_id(), ret, x["variant_id"], qty, x["unit_cost_paise"], tax)
        post_movement(tx, x["variant_id"], "PURCHASE_RETURN", "SALEABLE", -1, qty, None,
                      "PURCHASE_RETURN", ret, field(f, "reason"), raw)
        parts, gstin, place = split_tax(tx, order["supplier_id"], tax)
        insert(tx, "tax_transactions", new_id(), "INPUT", "PURCHASE_RETURN", ret, stamp[:10], gstin, place,
               x["hsn_code_snapshot"], round(qty * x["unit_cost_paise"]), *parts, 1, stamp)
    refresh(tx, "supplier", inv)


def move(tx, f, raw, order, allowed, status):
    if not raw and order["status"] not in allowed:
        raise ValueError(f"Not allowed while the order is {order['status']}")
    set_status(tx, order["po_id"], status)


ACTIONS = {
    "confirm": ("Confirm purchase order", lambda *a: move(*a, ("DRAFT",), "ORDERED")),
    "cancel": ("Cancel purchase order", lambda *a: move(*a, ("DRAFT", "ORDERED"), "CANCELLED")),
    "receive": ("Receive goods", receive),
    "invoice": ("Record purchase invoice", invoice),
    "return": ("Purchase return", give_back),
}