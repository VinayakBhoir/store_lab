"""Read queries for the inventory module."""
from core import db


def snapshot(vid):
    conn = db.get_db()
    row = conn.execute("SELECT saleable_qty, damaged_qty, avg_unit_cost_paise, total_value_paise "
                       "FROM stock_balances WHERE variant_id=?", (vid,)).fetchone()
    out = dict(row) if row else {}
    out["movements"] = conn.execute("SELECT COUNT(*) FROM stock_movements WHERE variant_id=?", (vid,)).fetchone()[0]
    out["adjustments"] = conn.execute("SELECT COUNT(*) FROM stock_adjustments").fetchone()[0]
    return out


def search_stock(q, low):
    return db.get_db().execute(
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


def variant_options():
    return db.get_db().execute(
        "SELECT v.variant_id, v.sku, p.product_name FROM product_variants v "
        "JOIN products p USING(product_id) ORDER BY v.sku").fetchall()


def movement_history(vid, kind):
    return db.get_db().execute(
        "SELECT m.created_at, v.sku, m.movement_type, m.stock_bucket, m.qty_in, m.qty_out, "
        "m.unit_cost_paise, m.reason FROM stock_movements m JOIN product_variants v USING(variant_id) "
        "WHERE (?='' OR m.variant_id=?) AND (?='' OR m.movement_type=?) "
        "ORDER BY m.created_at DESC LIMIT 200", (vid, vid, kind, kind)).fetchall()


def movement_kinds():
    return [r[0] for r in db.get_db().execute(
        "SELECT DISTINCT movement_type FROM stock_movements ORDER BY 1")]