"""Stock write operations. `post_movement` is also used by purchases and sales."""
from datetime import datetime

from core.utils import field, new_id, now, number, numeric, require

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