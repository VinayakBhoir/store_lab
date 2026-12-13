import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import db
import oplog
from inventory import post_movement
from products import field, new_id, now, require
from purchases import doc_no, insert, num

bp = Blueprint("sales", __name__, url_prefix="/module/sales")


def snapshot():
    conn = db.get_db()
    out = {f"{t} rows": conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
           for t in ("sales", "sale_items", "receipts", "payment_allocations", "stock_movements", "tax_transactions")}
    for r in conn.execute("SELECT invoice_no, status, payment_status FROM sales"):
        out[f"{r[0]} status"] = f"{r[1]} / {r[2]}"
    for r in conn.execute("SELECT v.sku, b.saleable_qty FROM stock_balances b JOIN product_variants v USING(variant_id)"):
        out[f"{r[0]} stock"] = r[1]
    for table, number_col, column in [("receipts", "receipt_no", "status"),
                                      ("supplier_payments", "payment_no", "status"),
                                      ("purchase_invoices", "supplier_invoice_no", "payment_status")]:
        for r in conn.execute(f"SELECT {number_col}, {column} FROM {table}"):
            out[f"{r[0]} {column}"] = r[1]
    return out


def run(operation, work):
    f, raw = request.form, "raw" in request.form
    before, error, result = snapshot(), "", None
    try:
        with db.transaction() as tx:
            result = work(tx, f, raw)
            if "fail" in f:
                raise ValueError("Simulated failure after all writes (rollback test)")
    except (sqlite3.Error, ValueError, TypeError, OverflowError, ZeroDivisionError) as exc:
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


def read_lines(tx, f, raw):
    lines, seen = [], set()
    columns = [f.getlist(k) for k in ("variant", "qty", "price", "disc", "gst")]
    for vid, qty, price, disc, gst in zip(*columns):
        if not vid:
            continue
        item = tx.execute(
            "SELECT v.sku, v.status AS vs, p.status AS ps, p.product_name, h.hsn_code, "
            "pr.mrp_paise AS mrp, pr.selling_price_paise AS price FROM product_variants v "
            "JOIN products p USING(product_id) LEFT JOIN hsn_codes h USING(hsn_id) "
            "LEFT JOIN price_history pr ON pr.variant_id=v.variant_id AND pr.effective_to IS NULL "
            "WHERE v.variant_id=?", (vid,)).fetchone()
        if not item:
            raise ValueError("Product variant not found")
        row = {"qty": qty, "price": price, "disc": disc, "gst": gst}
        x = dict(item, vid=vid, qty=num(row, "qty", "Quantity", raw),
                 disc=num(row, "disc", "Discount", raw, 100), rate=num(row, "gst", "GST rate", raw, 100))
        if price.strip():
            x["price"] = num(row, "price", "Price", raw, 100)
        if x["price"] is None:
            raise ValueError(f"{x['sku']} has no selling price")
        x["mrp"] = x["price"] if x["mrp"] is None else x["mrp"]
        if not raw:
            if vid in seen:
                raise ValueError("Add each product only once")
            if x["vs"] != "ACTIVE" or x["ps"] != "ACTIVE":
                raise ValueError(f"{x['sku']} is not active")
            if x["qty"] <= 0:
                raise ValueError("Quantity must be greater than zero")
            if x["price"] > x["mrp"]:
                raise ValueError(f"{x['sku']}: price is above MRP")
            if x["disc"] > x["qty"] * x["price"]:
                raise ValueError(f"{x['sku']}: discount is larger than the line amount")
        seen.add(vid)
        lines.append(x)
    if not lines:
        raise ValueError("Add at least one product")
    return lines


def create_sale(tx, f, raw):
    lines = read_lines(tx, f, raw)
    mode = field(f, "pricing_mode")
    cid = field(f, "customer_id")
    customer = tx.execute("SELECT * FROM customers WHERE customer_id=?", (cid,)).fetchone() if cid else None
    if cid and not raw and (not customer or customer["status"] != "ACTIVE"):
        raise ValueError("Choose an active customer")
    store = tx.execute("SELECT state_code FROM store_profiles").fetchone()
    home = store[0] if store else "27"
    place = customer["state_code"] if customer else home

    # spread the bill discount over lines in proportion to their value
    bill = num(f, "bill_disc", "Bill discount", raw, 100)
    nets = [round(x["qty"] * x["price"] - x["disc"]) for x in lines]
    base, left = sum(nets), bill
    if not raw and bill > base:
        raise ValueError("Bill discount is larger than the bill")
    for i, (x, net) in enumerate(zip(lines, nets)):
        share = left if i == len(lines) - 1 else round(bill * net / base) if base else 0
        left -= share
        net -= share
        if mode == "GST_EXCLUSIVE":
            taxable, tax = net, round(net * x["rate"] / 10000)
        else:
            taxable = round(net * 10000 / (10000 + x["rate"]))
            tax = net - taxable
        parts = (tax // 2, tax - tax // 2, 0) if place == home else (0, 0, tax)
        x.update(discount=x["disc"] + share, taxable=taxable, tax=tax, parts=parts, total=taxable + tax)

    exact = sum(x["total"] for x in lines)
    grand = (exact + 50) // 100 * 100  # round to the nearest rupee
    paid = num(f, "paid", "Amount paid", raw, 100) if field(f, "paid") else grand
    unpaid = grand - paid
    if not raw:
        if paid > grand:
            raise ValueError("Payment is more than the invoice total")
        if unpaid > 0:
            if not customer or not customer["credit_enabled"]:
                raise ValueError("Full payment is required unless the customer has credit enabled")
            due = tx.execute(
                "SELECT COALESCE(SUM(s.grand_total_paise - (SELECT COALESCE(SUM(a.allocated_paise),0) "
                "FROM payment_allocations a JOIN receipts r ON r.receipt_id=a.source_id AND r.status='POSTED' "
                "WHERE a.target_type='SALE' AND a.target_id=s.sale_id)),0) "
                "FROM sales s WHERE s.customer_id=? AND s.status<>'CANCELLED'", (cid,)).fetchone()[0]
            if due + unpaid > customer["credit_limit_paise"]:
                raise ValueError("This sale exceeds the customer's credit limit")
    status = "PAID" if unpaid <= 0 else "PARTIALLY_PAID" if paid > 0 else "UNPAID"

    sid, stamp = new_id(), now()
    insert(tx, "sales", sid, doc_no("INV"), stamp[:10], cid,
           customer["customer_name"] if customer else "Walk-in customer",
           customer["gstin"] if customer else None, place, mode,
           sum(round(x["qty"] * x["price"]) for x in lines), sum(x["discount"] for x in lines),
           sum(x["tax"] for x in lines), grand - exact, grand, status, "COMPLETED",
           field(f, "key"), "lab", stamp, stamp)
    for x in lines:
        cost = tx.execute("SELECT avg_unit_cost_paise FROM stock_balances WHERE variant_id=?", (x["vid"],)).fetchone()
        insert(tx, "sale_items", new_id(), sid, x["vid"], x["sku"], x["product_name"], x["hsn_code"], x["qty"],
               x["mrp"], x["price"], cost[0] if cost else 0, x["discount"], x["taxable"], x["rate"],
               *x["parts"], x["total"])
        post_movement(tx, x["vid"], "SALE", "SALEABLE", -1, x["qty"], None, "SALE", sid, "Sale", raw)
        insert(tx, "tax_transactions", new_id(), "OUTPUT", "SALE", sid, stamp[:10],
               customer["gstin"] if customer else None, place, x["hsn_code"], x["taxable"], *x["parts"], 0, stamp)
    if paid:
        require(f, raw, "method")
        rid = new_id()
        insert(tx, "receipts", rid, doc_no("RCP"), cid, stamp[:10], field(f, "method"), paid,
               field(f, "reference"), "POSTED", "lab", stamp)
        insert(tx, "payment_allocations", new_id(), "RECEIPT", rid, "SALE", sid, paid, stamp)
    return sid


def cancel_sale(tx, f, raw, sid):
    sale = tx.execute("SELECT * FROM sales WHERE sale_id=?", (sid,)).fetchone()
    if not raw and sale["status"] != "COMPLETED":
        raise ValueError(f"A {sale['status']} sale cannot be cancelled")
    require(f, raw, "reason")
    stamp = now()
    for x in tx.execute("SELECT * FROM sale_items WHERE sale_id=?", (sid,)).fetchall():
        post_movement(tx, x["variant_id"], "CUSTOMER_RETURN", "SALEABLE", 1, x["qty"], x["unit_cost_paise"],
                      "SALE_CANCEL", sid, field(f, "reason"), raw)
        insert(tx, "tax_transactions", new_id(), "OUTPUT", "SALE", sid, stamp[:10], sale["customer_gstin_snapshot"],
               sale["place_of_supply"], x["hsn_code_snapshot"], -x["taxable_paise"], -x["cgst_paise"],
               -x["sgst_paise"], -x["igst_paise"], 0, stamp)
    tx.execute("UPDATE receipts SET status='REVERSED' WHERE receipt_id IN (SELECT source_id FROM payment_allocations "
               "WHERE source_type='RECEIPT' AND target_type='SALE' AND target_id=?)", (sid,))
    tx.execute("UPDATE sales SET status='CANCELLED', payment_status='UNPAID', updated_at=? WHERE sale_id=?",
               (stamp, sid))


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        sid = run("Create sale", create_sale)
        return redirect(url_for(".detail", sid=sid) if sid else url_for(".index"))
    conn = db.get_db()
    q, status = request.args.get("q", ""), request.args.get("status", "")
    rows = conn.execute(
        "SELECT * FROM sales WHERE (invoice_no || ' ' || customer_name_snapshot) LIKE ? AND (?='' OR status=?) "
        "ORDER BY created_at DESC", (f"%{q}%", status, status)).fetchall()
    return render_template(
        "sales.html", rows=rows, q=q, status=status, key=new_id(),
        customers=conn.execute("SELECT customer_id, customer_name FROM customers ORDER BY 2").fetchall(),
        methods=conn.execute("SELECT payment_method_id, method_name FROM payment_methods WHERE is_active=1").fetchall(),
        variants=conn.execute("SELECT v.variant_id, v.sku, p.product_name FROM product_variants v "
                              "JOIN products p USING(product_id) ORDER BY v.sku").fetchall())


@bp.post("/seed")
def seed():
    def work(tx, f, raw):
        stamp = now()
        for code, name in [("CASH", "Cash"), ("UPI", "UPI"), ("BANK", "Bank transfer")]:
            tx.execute("INSERT OR IGNORE INTO financial_accounts VALUES (?,?,?,NULL,NULL,NULL,?,0,'ACTIVE',?,?)",
                       (f"fa-{code}", f"Test {name} account", code, f"gl-{code}", stamp, stamp))
            tx.execute("INSERT OR IGNORE INTO payment_methods VALUES (?,?,?,?,1,?)",
                       (f"pm-{code}", code, name, f"fa-{code}", stamp))

    run("Add payment seed data", work)
    return redirect(url_for(".index"))


@bp.route("/<sid>")
def detail(sid):
    conn = db.get_db()
    sale = conn.execute("SELECT * FROM sales WHERE sale_id=?", (sid,)).fetchone()
    if not sale:
        abort(404)
    return render_template(
        "sale_detail.html", s=sale,
        items=conn.execute("SELECT * FROM sale_items WHERE sale_id=?", (sid,)).fetchall(),
        payments=conn.execute(
            "SELECT r.receipt_no, m.method_name, a.allocated_paise, r.status FROM payment_allocations a "
            "JOIN receipts r ON r.receipt_id=a.source_id JOIN payment_methods m USING(payment_method_id) "
            "WHERE a.target_type='SALE' AND a.target_id=?", (sid,)).fetchall())


@bp.post("/<sid>/cancel")
def cancel(sid):
    if not db.get_db().execute("SELECT 1 FROM sales WHERE sale_id=?", (sid,)).fetchone():
        abort(404)
    run("Cancel sale", lambda tx, f, raw: cancel_sale(tx, f, raw, sid))
    return redirect(url_for(".detail", sid=sid))
