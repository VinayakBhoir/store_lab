import re
import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from core import db
from core import oplog
from products_old import field, new_id, now, number, require

bp = Blueprint("suppliers", __name__, url_prefix="/module/suppliers")

FORMATS = {
    "phone": (r"\+?[0-9 -]{7,15}", "Phone must be 7 to 15 digits"),
    "email": (r"[^@\s]+@[^@\s]+\.[^@\s]+", "Email address is not valid"),
    "gstin": (r"[0-9]{2}[A-Z0-9]{13}", "GSTIN must be 15 characters starting with the state code"),
    "state_code": (r"[0-9]{2}", "State code must be two digits"),
}


def snapshot():
    conn, out = db.get_db(), {}
    for label, key, table in [("supplier", "supplier_id", "suppliers"),
                              ("customer", "customer_id", "customers"),
                              ("address", "address_id", "party_addresses"),
                              ("mapping", "mapping_id", "supplier_variant_mappings"),
    ]:
        for row in conn.execute(f"SELECT * FROM {table}"):
            for col in row.keys():
                if col not in (key, "created_at", "updated_at"):
                    out[f"{label} {row[key][:8]} {col}"] = row[col]
    return out


def run(operation, expected, work):
    data = {k: v for k, v in request.form.items() if v}
    before, error = snapshot(), ""
    try:
        with db.transaction() as tx:
            work(tx, request.form, "raw" in request.form)
    except (sqlite3.Error, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    after = snapshot()
    changes = "; ".join(f"{k}: {before.get(k)} -> {after.get(k)}"
                        for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k))
    if error:
        actual = "Rolled back, records unchanged" if before == after else "Records CHANGED despite error"
    else:
        actual = "Re-read after commit: " + ("changes found" if changes else "no differences")
    oplog.record(operation, not error, input=str(data), expected=expected,
                 actual=actual, changes=changes or "None", error=error)
    flash(f"{operation} failed. {error}. {actual}." if error else
          f"{operation} succeeded. {changes or 'No values changed.'}", "error" if error else "ok")
    return not error


def upsert(tx, table, key, row_id, values):
    if row_id:
        sets = ", ".join(f"{c}=?" for c in values)
        if tx.execute(f"UPDATE {table} SET {sets} WHERE {key}=?", [*values.values(), row_id]).rowcount != 1:
            raise ValueError("Record not found")
    else:
        values[key] = new_id()
        tx.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                   list(values.values()))


def save_supplier(tx, f, raw, sid=None):
    require(f, raw, "supplier_name", "supplier_code", "state_code")
    if not raw:
        for name, (pattern, message) in FORMATS.items():
            if field(f, name) and not re.fullmatch(pattern, field(f, name)):
                raise ValueError(message)
    values = {k: field(f, k) for k in ("supplier_code", "supplier_name", "contact_person",
                                       "phone", "email", "gstin", "state_code")}
    values.update(payment_terms_days=number(field(f, "payment_terms_days") or "0", raw),
                  status=field(f, "status") or "ACTIVE", updated_at=now())
    if not sid:
        values["created_at"] = now()
    upsert(tx, "suppliers", "supplier_id", sid, values)


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        run("Create supplier", "One supplier added", save_supplier)
        return redirect(url_for(".index"))
    q, status = request.args.get("q", ""), request.args.get("status", "")
    rows = db.get_db().execute(
        "SELECT * FROM suppliers WHERE (COALESCE(supplier_name,'') || ' ' || COALESCE(supplier_code,'') || ' ' "
        "|| COALESCE(phone,'')) LIKE ? AND (?='' OR status=?) ORDER BY supplier_name",
        (f"%{q}%", status, status)).fetchall()
    return render_template("suppliers.html", rows=rows, q=q, status=status)


@bp.route("/<sid>", methods=["GET", "POST"])
def detail(sid):
    conn = db.get_db()
    supplier = conn.execute("SELECT * FROM suppliers WHERE supplier_id=?", (sid,)).fetchone()
    if not supplier:
        abort(404)
    if request.method == "POST":
        run("Edit supplier", "Supplier updated", lambda tx, f, raw: save_supplier(tx, f, raw, sid))
        return redirect(url_for(".detail", sid=sid))
    q = lambda sql: conn.execute(sql, (sid,)).fetchall()
    history = {
        "Purchase orders": q("SELECT po_number, order_date, status FROM purchase_orders WHERE supplier_id=? ORDER BY order_date DESC"),
        "Goods receipts": q("SELECT grn_number, received_date, status FROM goods_receipts WHERE supplier_id=? ORDER BY received_date DESC"),
        "Purchase invoices (totals in paise)": q("SELECT supplier_invoice_no, invoice_date, grand_total_paise, payment_status, status FROM purchase_invoices WHERE supplier_id=? ORDER BY invoice_date DESC"),
        "Payments (amounts in paise)": q("SELECT payment_no, payment_date, amount_paise, status FROM supplier_payments WHERE supplier_id=? ORDER BY payment_date DESC"),
    }
    return render_template(
        "supplier_detail.html", s=supplier, history=history,
        addresses=q("SELECT * FROM party_addresses WHERE party_type='SUPPLIER' AND party_id=?"),
        mappings=q("SELECT m.*, v.sku FROM supplier_variant_mappings m JOIN product_variants v USING(variant_id) WHERE m.supplier_id=?"),
        variants=conn.execute("SELECT v.variant_id, v.sku, p.product_name FROM product_variants v "
                              "JOIN products p USING(product_id) ORDER BY v.sku").fetchall())


@bp.post("/<sid>/address")
def address(sid):
    def work(tx, f, raw):
        require(f, raw, "line1", "city", "state", "state_code")
        if not raw and not tx.execute("SELECT 1 FROM suppliers WHERE supplier_id=?", (sid,)).fetchone():
            raise ValueError("Supplier not found")
        default = int("is_default" in f)
        if default and not raw:
            tx.execute("UPDATE party_addresses SET is_default=0 WHERE party_type='SUPPLIER' AND party_id=?", (sid,))
        values = {k: field(f, k) for k in ("address_type", "line1", "line2", "city", "state", "state_code", "postal_code")}
        values.update(party_type="SUPPLIER", party_id=sid, is_default=default, created_at=now(), updated_at=now())
        upsert(tx, "party_addresses", "address_id", None, values)

    run("Add supplier address", "Address added", work)
    return redirect(url_for(".detail", sid=sid))


@bp.post("/<sid>/mapping")
def mapping(sid):
    def work(tx, f, raw):
        require(f, raw, "variant_id")
        upsert(tx, "supplier_variant_mappings", "mapping_id", field(f, "mapping_id"), {
            "supplier_id": sid, "variant_id": field(f, "variant_id"), "supplier_sku": field(f, "supplier_sku"),
            "last_purchase_cost_paise": number(field(f, "cost") or "0", raw, 100),
            "lead_time_days": number(field(f, "lead") or "0", raw), "updated_at": now()})

    run("Save supplier product", "One mapping per supplier and variant", work)
    return redirect(url_for(".detail", sid=sid))


@bp.post("/<sid>/remove")
def remove(sid):
    """Removes an address, a product mapping, or the supplier itself."""
    f = request.form
    address_id, mapping_id = f.get("address_id"), f.get("mapping_id")

    def work(tx, f, raw):
        if address_id:
            tx.execute("DELETE FROM party_addresses WHERE address_id=? AND party_id=?", (address_id, sid))
        elif mapping_id:
            tx.execute("DELETE FROM supplier_variant_mappings WHERE mapping_id=? AND supplier_id=?", (mapping_id, sid))
        else:
            if not raw:
                # no foreign key links addresses to suppliers, so the app cleans them up
                tx.execute("DELETE FROM party_addresses WHERE party_type='SUPPLIER' AND party_id=?", (sid,))
            tx.execute("DELETE FROM suppliers WHERE supplier_id=?", (sid,))

    what = "address" if address_id else "supplier product" if mapping_id else "supplier"
    ok = run(f"Delete {what}", "Deleted if unused, otherwise blocked by foreign keys", work)
    gone = ok and what == "supplier"
    return redirect(url_for(".index") if gone else url_for(".detail", sid=sid))
