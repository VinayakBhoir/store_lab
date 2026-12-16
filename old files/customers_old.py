import re

from flask import Blueprint, abort, redirect, render_template, request, url_for

from core import db
from products_old import field, now, number, require
from suppliers_old import FORMATS, run, upsert

bp = Blueprint("customers", __name__, url_prefix="/module/customers")


def save_customer(tx, f, raw, cid=None):
    require(f, raw, "customer_name", "customer_code", "state_code")
    limit = number(field(f, "credit_limit") or "0", raw, 100)
    credit = int("credit_enabled" in f)
    if not raw:
        for name, (pattern, message) in FORMATS.items():
            if field(f, name) and not re.fullmatch(pattern, field(f, name)):
                raise ValueError(message)
        if field(f, "gstin") and field(f, "gstin")[:2] != field(f, "state_code"):
            raise ValueError("GSTIN state code does not match the customer's state code")
        if limit and not credit:
            raise ValueError("Enable credit before setting a credit limit")
        if field(f, "phone") and tx.execute("SELECT 1 FROM customers WHERE phone=? AND customer_id IS NOT ?",
                                            (field(f, "phone"), cid)).fetchone():
            raise ValueError("Another customer already has this phone number")
    values = {k: field(f, k) for k in ("customer_code", "customer_name", "phone", "email", "gstin", "state_code")}
    values.update(customer_type=field(f, "customer_type") or "INDIVIDUAL", credit_enabled=credit,
                  credit_limit_paise=limit, status=field(f, "status") or "ACTIVE", updated_at=now())
    if not cid:
        values["created_at"] = now()
    upsert(tx, "customers", "customer_id", cid, values)


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        run("Create customer", "One customer added", save_customer)
        return redirect(url_for(".index"))
    a = request.args
    q, status, kind = a.get("q", ""), a.get("status", ""), a.get("type", "")
    rows = db.get_db().execute(
        "SELECT * FROM customers WHERE (COALESCE(customer_name,'') || ' ' || COALESCE(customer_code,'') || ' ' "
        "|| COALESCE(phone,'')) LIKE ? AND (?='' OR status=?) AND (?='' OR customer_type=?) ORDER BY customer_name",
        (f"%{q}%", status, status, kind, kind)).fetchall()
    return render_template("customers.html", rows=rows, q=q, status=status, kind=kind)


@bp.route("/<cid>", methods=["GET", "POST"])
def detail(cid):
    conn = db.get_db()
    customer = conn.execute("SELECT * FROM customers WHERE customer_id=?", (cid,)).fetchone()
    if not customer:
        abort(404)
    if request.method == "POST":
        run("Edit customer", "Customer updated", lambda tx, f, raw: save_customer(tx, f, raw, cid))
        return redirect(url_for(".detail", cid=cid))
    q = lambda sql: conn.execute(sql, (cid,)).fetchall()
    history = {
        "Sales (totals in paise)": q("SELECT invoice_no, sale_date, grand_total_paise, payment_status, status FROM sales WHERE customer_id=? ORDER BY sale_date DESC"),
        "Returns (refunds in paise)": q("SELECT credit_note_no, return_date, total_refund_paise, status FROM sale_returns WHERE customer_id=? ORDER BY return_date DESC"),
        "Receipts (amounts in paise)": q("SELECT receipt_no, receipt_date, amount_paise, status FROM receipts WHERE customer_id=? ORDER BY receipt_date DESC"),
    }
    return render_template("customer_detail.html", c=customer, history=history,
                           addresses=q("SELECT * FROM party_addresses WHERE party_type='CUSTOMER' AND party_id=?"))


@bp.post("/<cid>/address")
def address(cid):
    def work(tx, f, raw):
        require(f, raw, "line1", "city", "state", "state_code")
        default = int("is_default" in f)
        if default and not raw:
            tx.execute("UPDATE party_addresses SET is_default=0 WHERE party_type='CUSTOMER' AND party_id=?", (cid,))
        values = {k: field(f, k) for k in ("address_type", "line1", "line2", "city", "state", "state_code", "postal_code")}
        values.update(party_type="CUSTOMER", party_id=cid, is_default=default, created_at=now(), updated_at=now())
        upsert(tx, "party_addresses", "address_id", None, values)

    run("Add customer address", "Address added", work)
    return redirect(url_for(".detail", cid=cid))


@bp.post("/<cid>/remove")
def remove(cid):
    address_id = request.form.get("address_id")

    def work(tx, f, raw):
        if address_id:
            tx.execute("DELETE FROM party_addresses WHERE address_id=? AND party_id=?", (address_id, cid))
            return
        if not raw:
            tx.execute("DELETE FROM party_addresses WHERE party_type='CUSTOMER' AND party_id=?", (cid,))
        tx.execute("DELETE FROM customers WHERE customer_id=?", (cid,))

    ok = run("Delete address" if address_id else "Delete customer",
             "Deleted if unused, otherwise blocked by foreign keys", work)
    return redirect(url_for(".index") if ok and not address_id else url_for(".detail", cid=cid))
