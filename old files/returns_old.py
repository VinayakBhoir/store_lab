from flask import Blueprint, redirect, render_template, request, url_for

from core import db
from inventory_old import post_movement
from payments_old import invoices, status_of
from products_old import field, new_id, now, require
from purchases_old import doc_no, insert, num
from sales_old import run

bp = Blueprint("returns", __name__, url_prefix="/module/returns")

ITEMS = """
SELECT i.*,
 (SELECT COALESCE(SUM(r.qty),0) FROM sale_return_items r JOIN sale_returns h USING(sale_return_id)
  WHERE r.original_sale_item_id=i.sale_item_id AND h.status='COMPLETED') AS returned
FROM sale_items i WHERE i.sale_id=?
"""


def refundable(conn, sale_id):
    """Money paid beyond what is still owed after returns."""
    for x in invoices(conn, "customer"):
        if x["id"] == sale_id:
            return max(0, x["paid"] - max(0, x["total"]))
    return 0


def update_payment_status(tx, sale_id):
    for x in invoices(tx, "customer"):
        if x["id"] == sale_id:
            tx.execute("UPDATE sales SET payment_status=?, updated_at=? WHERE sale_id=?",
                       (status_of(x["total"], x["paid"]), now(), sale_id))


def issue_refund(tx, f, raw, return_id, sale_id, customer_id, amount):
    require(f, raw, "method")
    if not raw and amount > refundable(tx, sale_id):
        raise ValueError(f"Only {refundable(tx, sale_id)} paise can be refunded")
    rid, stamp = new_id(), now()
    insert(tx, "refunds", rid, doc_no("RF"), return_id, customer_id, stamp[:10], field(f, "method"),
           amount, field(f, "reference"), "POSTED", "lab", stamp)
    insert(tx, "payment_allocations", new_id(), "REFUND", rid, "SALE_RETURN", return_id, amount, stamp)


def create_return(tx, f, raw):
    require(f, raw, "sale_id", "reason")
    sale = tx.execute("SELECT * FROM sales WHERE sale_id=?", (field(f, "sale_id"),)).fetchone()
    if not sale:
        raise ValueError("Sale not found")
    if not raw and sale["status"] not in ("COMPLETED", "PARTIALLY_RETURNED"):
        raise ValueError(f"A {sale['status']} sale cannot be returned")
    sid, ret, stamp, chosen = sale["sale_id"], new_id(), now(), []
    for x in tx.execute(ITEMS, (sid,)).fetchall():
        qty = num(f, f"qty_{x['sale_item_id']}", "Return quantity", raw)
        if not qty:
            continue
        sold, done = x["qty"], x["returned"]
        if not raw and (qty < 0 or qty > sold - done):
            raise ValueError(f"{x['sku_snapshot']}: only {sold - done} can be returned")

        def share(value):  # cumulative rounding, so part returns add up exactly
            return round(value * (done + qty) / sold) - round(value * done / sold)

        parts = [share(x[c]) for c in ("cgst_paise", "sgst_paise", "igst_paise")]
        chosen.append((x, qty, f.get(f"cond_{x['sale_item_id']}", "SALEABLE"),
                       share(x["line_total_paise"]), share(x["taxable_paise"]), parts))
    if not chosen:
        raise ValueError("Enter a return quantity")

    total = sum(c[3] for c in chosen)
    sold_all = tx.execute("SELECT SUM(qty) FROM sale_items WHERE sale_id=?", (sid,)).fetchone()[0]
    before_qty = sum(x["returned"] for x in tx.execute(ITEMS, (sid,)).fetchall())
    complete = before_qty + sum(c[1] for c in chosen) >= sold_all
    if complete and not raw:  # the final return also gives back the invoice round-off
        earlier = tx.execute("SELECT COALESCE(SUM(total_refund_paise),0) FROM sale_returns "
                             "WHERE original_sale_id=? AND status='COMPLETED'", (sid,)).fetchone()[0]
        total = sale["grand_total_paise"] - earlier

    insert(tx, "sale_returns", ret, doc_no("CN"), sid, sale["customer_id"], stamp[:10], total,
           field(f, "reason"), "COMPLETED", "lab", stamp)
    for x, qty, condition, value, taxable, parts in chosen:
        insert(tx, "sale_return_items", new_id(), ret, x["sale_item_id"], x["variant_id"], qty, condition,
               value, sum(parts))
        post_movement(tx, x["variant_id"], "CUSTOMER_RETURN", condition, 1, qty, x["unit_cost_paise"],
                      "SALE_RETURN", ret, field(f, "reason"), raw)
        insert(tx, "tax_transactions", new_id(), "OUTPUT", "SALE_RETURN", ret, stamp[:10],
               sale["customer_gstin_snapshot"], sale["place_of_supply"], x["hsn_code_snapshot"], taxable,
               *parts, 0, stamp)
    tx.execute("UPDATE sales SET status=?, updated_at=? WHERE sale_id=?",
               ("RETURNED" if complete else "PARTIALLY_RETURNED", stamp, sid))
    amount = num(f, "amount", "Refund amount", raw, 100) if field(f, "amount") else refundable(tx, sid)
    if amount:
        issue_refund(tx, f, raw, ret, sid, sale["customer_id"], amount)
    update_payment_status(tx, sid)


def later_refund(tx, f, raw):
    require(f, raw, "return_id", "amount")
    r = tx.execute("SELECT * FROM sale_returns WHERE sale_return_id=?", (field(f, "return_id"),)).fetchone()
    if not r:
        raise ValueError("Return not found")
    issue_refund(tx, f, raw, r["sale_return_id"], r["original_sale_id"], r["customer_id"],
                 num(f, "amount", "Refund amount", raw, 100))
    update_payment_status(tx, r["original_sale_id"])


def reverse_refund(tx, f, raw):
    row = tx.execute("SELECT f.status, r.original_sale_id FROM refunds f JOIN sale_returns r USING(sale_return_id) "
                     "WHERE f.refund_id=?", (field(f, "refund_id"),)).fetchone()
    if not row or (not raw and row["status"] != "POSTED"):
        raise ValueError("Refund not found or already reversed")
    tx.execute("UPDATE refunds SET status='REVERSED' WHERE refund_id=?", (field(f, "refund_id"),))
    update_payment_status(tx, row["original_sale_id"])


ACTIONS = {"create": ("Customer return", create_return), "refund": ("Issue refund", later_refund),
           "reverse": ("Reverse refund", reverse_refund)}


@bp.route("")
def index():
    conn = db.get_db()
    sid = request.args.get("sale", "")
    return render_template(
        "returns.html", sid=sid,
        sales=conn.execute("SELECT sale_id, invoice_no, customer_name_snapshot, status FROM sales "
                           "WHERE status<>'CANCELLED' ORDER BY created_at DESC").fetchall(),
        items=conn.execute(ITEMS, (sid,)).fetchall(),
        can_refund=refundable(conn, sid),
        returns=[(r, refundable(conn, r["original_sale_id"])) for r in conn.execute(
            "SELECT r.*, s.invoice_no FROM sale_returns r JOIN sales s ON s.sale_id=r.original_sale_id "
            "ORDER BY r.created_at DESC LIMIT 50").fetchall()],
        refunds=conn.execute("SELECT f.*, r.credit_note_no FROM refunds f JOIN sale_returns r USING(sale_return_id) "
                             "ORDER BY f.created_at DESC LIMIT 50").fetchall(),
        methods=conn.execute("SELECT payment_method_id, method_name FROM payment_methods WHERE is_active=1").fetchall())


@bp.post("/<action>")
def act(action):
    label, work = ACTIONS.get(action, ACTIONS["create"])
    run(label, work)
    return redirect(url_for(".index", sale=request.form.get("sale_id", "")))
