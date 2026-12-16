import sqlite3
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from core import db
from core import oplog
from products_old import field, new_id, now, number, require

bp = Blueprint("inventory", __name__, url_prefix="/module/inventory")

# action: (label, movement_type, direction)
ACTIONS = {
    "OPENING": ("Opening stock", "OPENING_STOCK", 1),
    "ADD": ("Add stock (adjustment)", "STOCK_ADJUSTMENT", 1),
    "REDUCE": ("Reduce stock (adjustment)", "STOCK_ADJUSTMENT", -1),
    "FOUND": ("Found stock", "FOUND_STOCK", 1),
    "DAMAGE": ("Mark as damaged", "DAMAGE", 0),
    "LOSS": ("Loss", "LOSS", -1),
    "USE": ("Internal use", "INTERNAL_USE", -1),
}


def post_movement(tx, vid, kind, bucket, sign, qty, cost, ref_type, ref_id, reason, raw):
    """Write one movement and update the balance. sign is +1 (in) or -1 (out).
    Purchases and sales will reuse this."""
    tx.execute("INSERT OR IGNORE INTO stock_balances (variant_id, updated_at) VALUES (?,?)", (vid, now()))
    b = tx.execute("SELECT * FROM stock_balances WHERE variant_id=?", (vid,)).fetchone()
    column = "damaged_qty" if bucket == "DAMAGED" else "saleable_qty"
    available = b[column] - (b["reserved_qty"] if bucket == "SALEABLE" else 0)
    if not raw and sign < 0 and qty > available:
        raise ValueError(f"Insufficient stock: {available} available, {qty} requested")
    avg, value = b["avg_unit_cost_paise"], b["total_value_paise"]
    if sign < 0 or cost is None:
        cost = avg
    saleable = b["saleable_qty"] + (sign * qty if bucket == "SALEABLE" else 0)
    damaged = b["damaged_qty"] + (sign * qty if bucket == "DAMAGED" else 0)
    value = round(value + sign * qty * cost)
    held = saleable + damaged
    if held == 0:
        value = 0
    elif sign > 0 and held > 0:
        avg = round(value / held)
    tx.execute("INSERT INTO stock_movements VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (new_id(), vid, kind, bucket, qty if sign > 0 else 0, qty if sign < 0 else 0,
                cost, ref_type, ref_id, reason, "lab", now()))
    tx.execute("UPDATE stock_balances SET saleable_qty=?, damaged_qty=?, avg_unit_cost_paise=?, "
               "total_value_paise=?, last_movement_at=?, updated_at=? WHERE variant_id=?",
               (saleable, damaged, avg, value, now(), now(), vid))


def numeric(value, label):
    if value is None or isinstance(value, int):
        return value
    try:
        return float(value)
    except ValueError:
        raise ValueError(f"{label} must be a number")


def apply(tx, f, raw):
    require(f, raw, "variant_id", "quantity", "reason")
    label, kind, direction = ACTIONS[f["action"]]
    vid = field(f, "variant_id")
    qty = numeric(number(field(f, "quantity"), raw), "Quantity")
    cost = numeric(number(field(f, "cost"), raw, 100), "Unit cost")
    if qty is None:
        raise ValueError("Quantity is required")
    bucket = "SALEABLE" if f["action"] in ("OPENING", "DAMAGE") else f.get("bucket", "SALEABLE")
    if not raw:
        if qty <= 0:
            raise ValueError("Quantity must be greater than zero")
        if f["action"] == "OPENING":
            if cost is None:
                raise ValueError("Opening stock needs a unit cost")
            if tx.execute("SELECT 1 FROM stock_movements WHERE variant_id=?", (vid,)).fetchone():
                raise ValueError("Opening stock is only allowed before any other movement")

    adj, stamp = new_id(), now()
    tx.execute("INSERT INTO stock_adjustments VALUES (?,?,?,?,'POSTED','lab',?,'lab',?,?)",
               (adj, f"ADJ-{datetime.now():%Y%m%d%H%M%S%f}", stamp[:10], field(f, "reason"), label, stamp, stamp))
    if direction:
        lines = [(bucket, direction)]
    else:  # damage moves units from saleable to damaged
        lines = [("SALEABLE", -1), ("DAMAGED", 1)]
    for line_bucket, sign in lines:
        current = tx.execute("SELECT avg_unit_cost_paise FROM stock_balances WHERE variant_id=?", (vid,)).fetchone()
        line_cost = cost if cost is not None and direction > 0 else (current[0] if current else 0)
        tx.execute("INSERT INTO stock_adjustment_items VALUES (?,?,?,?,?,?)",
                   (new_id(), adj, vid, line_bucket, sign * qty, line_cost))
        post_movement(tx, vid, kind, line_bucket, sign, qty, line_cost, "STOCK_ADJUSTMENT", adj,
                      field(f, "reason"), raw)
    if "fail" in f:
        raise ValueError("Simulated failure after all writes (rollback test)")


def snapshot(vid):
    conn = db.get_db()
    row = conn.execute("SELECT saleable_qty, damaged_qty, avg_unit_cost_paise, total_value_paise "
                       "FROM stock_balances WHERE variant_id=?", (vid,)).fetchone()
    out = dict(row) if row else {}
    out["movements"] = conn.execute("SELECT COUNT(*) FROM stock_movements WHERE variant_id=?", (vid,)).fetchone()[0]
    out["adjustments"] = conn.execute("SELECT COUNT(*) FROM stock_adjustments").fetchone()[0]
    return out


@bp.route("", methods=["GET", "POST"])
def index():
    conn = db.get_db()
    if request.method == "POST":
        f = request.form
        vid, label = f.get("variant_id"), ACTIONS.get(f.get("action"), ("Unknown",))[0]
        before, error = snapshot(vid), ""
        try:
            with db.transaction() as tx:
                apply(tx, f, "raw" in f)
        except (sqlite3.Error, ValueError, KeyError, OverflowError) as exc:
            error = f"{type(exc).__name__}: {exc}"
        after = snapshot(vid)
        changes = "; ".join(f"{k}: {before.get(k)} -> {v}" for k, v in after.items() if before.get(k) != v)
        if error:
            actual = "Rolled back, stock unchanged" if before == after else "Stock CHANGED despite error"
        else:
            actual = "Re-read after commit: " + (changes or "no differences")
        oplog.record(label, not error, input=str({k: v for k, v in f.items() if v}),
                     expected="Balance, movement and adjustment saved together",
                     actual=actual, changes=changes or "None", error=error)
        flash(f"{label} failed. {error}. {actual}." if error else f"{label} succeeded. {changes}",
              "error" if error else "ok")
        return redirect(url_for(".index"))

    q, low = request.args.get("q", ""), "low" in request.args
    rows = conn.execute(
        "SELECT v.variant_id, v.sku, p.product_name, v.reorder_level, "
        "COALESCE(b.saleable_qty,0) AS saleable, COALESCE(b.damaged_qty,0) AS damaged, "
        "COALESCE(b.reserved_qty,0) AS reserved, COALESCE(b.avg_unit_cost_paise,0) AS cost, "
        "COALESCE(b.total_value_paise,0) AS value, "
        "(SELECT COALESCE(SUM(qty_in-qty_out),0) FROM stock_movements m WHERE m.variant_id=v.variant_id AND stock_bucket='SALEABLE') AS ledger_s, "
        "(SELECT COALESCE(SUM(qty_in-qty_out),0) FROM stock_movements m WHERE m.variant_id=v.variant_id AND stock_bucket='DAMAGED') AS ledger_d "
        "FROM product_variants v JOIN products p USING(product_id) "
        "LEFT JOIN stock_balances b USING(variant_id) "
        "WHERE (v.sku LIKE ? OR p.product_name LIKE ?) "
        "AND (?=0 OR COALESCE(b.saleable_qty,0)-COALESCE(b.reserved_qty,0) <= v.reorder_level) "
        "ORDER BY p.product_name, v.sku", (f"%{q}%", f"%{q}%", int(low))).fetchall()
    variants = conn.execute("SELECT v.variant_id, v.sku, p.product_name FROM product_variants v "
                            "JOIN products p USING(product_id) ORDER BY v.sku").fetchall()
    return render_template("inventory.html", rows=rows, variants=variants, actions=ACTIONS, q=q, low=low)


@bp.route("/history")
def history():
    vid, kind = request.args.get("variant", ""), request.args.get("type", "")
    conn = db.get_db()
    rows = conn.execute(
        "SELECT m.created_at, v.sku, m.movement_type, m.stock_bucket, m.qty_in, m.qty_out, "
        "m.unit_cost_paise, m.reason FROM stock_movements m JOIN product_variants v USING(variant_id) "
        "WHERE (?='' OR m.variant_id=?) AND (?='' OR m.movement_type=?) "
        "ORDER BY m.created_at DESC LIMIT 200", (vid, vid, kind, kind)).fetchall()
    kinds = [r[0] for r in conn.execute("SELECT DISTINCT movement_type FROM stock_movements ORDER BY 1")]
    return render_template("stock_history.html", rows=rows, kinds=kinds, vid=vid, kind=kind)
