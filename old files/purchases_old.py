import sqlite3
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from core import db
from core import oplog
from inventory_old import numeric, post_movement
from products_old import field, new_id, now, number, require

bp = Blueprint("purchases", __name__, url_prefix="/module/purchases")

WATCH = ("purchase_orders", "purchase_order_items", "goods_receipts", "goods_receipt_items",
         "purchase_invoices", "purchase_invoice_items", "purchase_returns",
         "purchase_return_items", "stock_movements", "tax_transactions")


def doc_no(prefix):
    return f"{prefix}-{datetime.now():%y%m%d%H%M%S%f}"


def num(f, key, label, raw, scale=1):
    value = numeric(number(field(f, key) or "0", raw, scale), label)
    return value


def insert(tx, table, *values):
    tx.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(values))})", values)


def snapshot():
    conn = db.get_db()
    out = {f"{t} rows": conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in WATCH}
    for r in conn.execute("SELECT po_number, status FROM purchase_orders"):
        out[f"{r[0]} status"] = r[1]
    for r in conn.execute("SELECT v.sku, b.saleable_qty FROM stock_balances b JOIN product_variants v USING(variant_id)"):
        out[f"{r[0]} stock"] = r[1]
    return out


def run(operation, work):
    f, raw = request.form, "raw" in request.form
    before, error, result = snapshot(), "", None
    try:
        with db.transaction() as tx:
            result = work(tx, f, raw)
            if "fail" in f:
                raise ValueError("Simulated failure after all writes (rollback test)")
    except (sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
        error, result = f"{type(exc).__name__}: {exc}", None
    after = snapshot()
    changes = "; ".join(f"{k}: {before.get(k)} -> {v}" for k, v in after.items() if before.get(k) != v)
    if error:
        actual = "Rolled back, nothing changed" if before == after else "Data CHANGED despite error"
    else:
        actual = "Re-read after commit: " + (changes or "no differences")
    oplog.record(operation, not error, input=str({k: v for k, v in f.items() if v}),
                 expected="All related records saved together", actual=actual,
                 changes=changes or "None", error=error)
    flash(f"{operation} failed. {error}. {actual}." if error else f"{operation} succeeded. {changes}",
          "error" if error else "ok")
    return result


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


LINES = """
SELECT i.*, v.sku, p.product_name,
 (SELECT COALESCE(SUM(g.received_qty),0) FROM goods_receipt_items g JOIN goods_receipts r USING(grn_id)
  WHERE r.po_id=i.po_id AND g.variant_id=i.variant_id AND r.status='POSTED') AS received
FROM purchase_order_items i JOIN product_variants v USING(variant_id) JOIN products p USING(product_id)
WHERE i.po_id=?
"""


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
    from payments_old import refresh  # imported here to avoid a circular import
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


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        pid = run("Create purchase order", create_order)
        return redirect(url_for(".detail", pid=pid) if pid else url_for(".index"))
    conn, status = db.get_db(), request.args.get("status", "")
    rows = conn.execute(
        "SELECT o.*, s.supplier_name, (SELECT COALESCE(SUM(ordered_qty*expected_unit_cost_paise),0) "
        "FROM purchase_order_items i WHERE i.po_id=o.po_id) AS total FROM purchase_orders o "
        "JOIN suppliers s USING(supplier_id) WHERE ?='' OR o.status=? ORDER BY o.created_at DESC",
        (status, status)).fetchall()
    return render_template(
        "purchases.html", rows=rows, status=status,
        suppliers=conn.execute("SELECT supplier_id, supplier_name FROM suppliers WHERE status='ACTIVE' ORDER BY 2").fetchall(),
        variants=conn.execute("SELECT v.variant_id, v.sku, p.product_name FROM product_variants v "
                              "JOIN products p USING(product_id) ORDER BY v.sku").fetchall())


@bp.route("/<pid>")
def detail(pid):
    conn = db.get_db()
    order = conn.execute("SELECT o.*, s.supplier_name FROM purchase_orders o JOIN suppliers s USING(supplier_id) "
                         "WHERE po_id=?", (pid,)).fetchone()
    if not order:
        abort(404)
    q = lambda sql, key: conn.execute(sql, (key,)).fetchall()
    receipts = [(g, q("SELECT g.*, v.sku FROM goods_receipt_items g JOIN product_variants v USING(variant_id) WHERE grn_id=?", g["grn_id"]),
                 q("SELECT * FROM purchase_invoices WHERE grn_id=?", g["grn_id"]))
                for g in q("SELECT * FROM goods_receipts WHERE po_id=? ORDER BY created_at", pid)]
    invoices = [(i, q("SELECT * FROM purchase_invoice_items WHERE purchase_invoice_id=?", i["purchase_invoice_id"]),
                 q("SELECT * FROM purchase_returns WHERE purchase_invoice_id=?", i["purchase_invoice_id"]))
                for _, _, found in receipts for i in found]
    return render_template("purchase_detail.html", o=order, lines=q(LINES, pid),
                           receipts=receipts, invoices=invoices)


@bp.post("/<pid>/<action>")
def act(pid, action):
    order = db.get_db().execute("SELECT * FROM purchase_orders WHERE po_id=?", (pid,)).fetchone()
    if not order or action not in ACTIONS:
        abort(404)
    label, work = ACTIONS[action]
    run(label, lambda tx, f, raw: work(tx, f, raw, order))
    return redirect(url_for(".detail", pid=pid))
