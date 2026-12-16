import sqlite3
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from core import db
from core import oplog

bp = Blueprint("products", __name__, url_prefix="/module/products")


def now():
    return datetime.now().isoformat(" ", "microseconds")


def new_id():
    return str(uuid.uuid4())


def field(f, key):
    return f.get(key, "").strip() or None


def number(text, raw, scale=1):
    """Whole number (scale=1) or rupees to paise (scale=100).
    With raw=True, bad values are passed through so the database is tested."""
    if text is None:
        return None
    try:
        value = Decimal(text) * scale
        if value == value.to_integral_value() and (raw or value >= 0):
            return int(value)
    except InvalidOperation:
        pass
    if raw:
        return text
    raise ValueError(f"'{text}' is not a valid non-negative amount or quantity")


def require(f, raw, *keys):
    missing = [k for k in keys if not field(f, k)]
    if missing and not raw:
        raise ValueError("Required: " + ", ".join(missing))


def snapshot(conn, pid):
    out = {}
    p = conn.execute("SELECT * FROM products WHERE product_id=?", (pid,)).fetchone()
    if p:
        for k in ("product_name", "product_code", "category_id", "subcategory_id", "brand_id", "status", "description"):
            out[k] = p[k]
    for v in conn.execute(VARIANTS, (pid,)):
        for k in ("sku", "variant_name", "unit_id", "reorder_level", "status", "mrp", "price", "barcodes"):
            out[f"{v['sku']} {k}"] = v[k]
    return out


VARIANTS = """
SELECT v.*, h.mrp_paise AS mrp, h.selling_price_paise AS price,
 (SELECT group_concat(barcode_value, ', ') FROM barcodes b WHERE b.variant_id=v.variant_id) AS barcodes,
 COALESCE(s.saleable_qty,0) AS stock, COALESCE(s.avg_unit_cost_paise,0) AS cost
FROM product_variants v
LEFT JOIN price_history h ON h.variant_id=v.variant_id AND h.effective_to IS NULL
LEFT JOIN stock_balances s ON s.variant_id=v.variant_id
WHERE v.product_id=? ORDER BY v.created_at
"""


def run(operation, pid, expected, work):
    """Run work in one transaction, then re-read the product to see what changed."""
    conn = db.get_db()
    data = {k: v for k, v in request.form.items() if v}
    before = snapshot(conn, pid)
    error = ""
    try:
        with db.transaction() as tx:
            work(tx)
    except (sqlite3.Error, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    after = snapshot(conn, pid)
    changes = "; ".join(f"{k}: {before.get(k)} -> {after.get(k)}"
                        for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k))
    if error:
        actual = "Rolled back, record unchanged" if before == after else "Record CHANGED despite error"
    else:
        actual = "Re-read after commit: " + ("changes found" if changes else "no differences")
    oplog.record(operation, not error, input=str(data), expected=expected,
                 actual=actual, changes=changes or "None", error=error)
    flash(f"{operation} failed. {error}. {actual}." if error else
          f"{operation} succeeded. {changes or 'No values changed.'}", "error" if error else "ok")
    return not error


def save_price(tx, vid, f, raw):
    mrp, price = number(field(f, "mrp"), raw, 100), number(field(f, "price"), raw, 100)
    old = tx.execute("SELECT mrp_paise, selling_price_paise FROM price_history "
                     "WHERE variant_id=? AND effective_to IS NULL", (vid,)).fetchone()
    if old and tuple(old) == (mrp, price):
        return
    if not raw:
        if mrp is None or price is None:
            raise ValueError("MRP and selling price are both required")
        if price > mrp:
            raise ValueError("Selling price cannot be higher than MRP")
    stamp = now()
    tx.execute("UPDATE price_history SET effective_to=? WHERE variant_id=? AND effective_to IS NULL", (stamp, vid))
    tx.execute("INSERT INTO price_history VALUES (?,?,?,?,?,NULL,?,?,?)",
               (new_id(), vid, mrp, price, stamp, "lab", "Product screen", stamp))


def save_variant(tx, pid, vid, f, raw):
    require(f, raw, "sku", "unit_id")
    values = [field(f, "sku"), field(f, "variant_name"), field(f, "unit_id"),
              number(field(f, "reorder_level") or "0", raw), field(f, "variant_status") or "ACTIVE", now()]
    if vid:
        done = tx.execute("UPDATE product_variants SET sku=?, variant_name=?, unit_id=?, reorder_level=?, "
                          "status=?, updated_at=? WHERE variant_id=? AND product_id=?", values + [vid, pid])
        if done.rowcount != 1:
            raise ValueError("Variant not found")
    else:
        vid = new_id()
        first = not tx.execute("SELECT 1 FROM product_variants WHERE product_id=?", (pid,)).fetchone()
        tx.execute("INSERT INTO product_variants (sku, variant_name, unit_id, reorder_level, status, updated_at, "
                   "variant_id, product_id, is_default_variant, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                   values + [vid, pid, int(first), now()])
    save_price(tx, vid, f, raw)
    if field(f, "barcode"):
        primary = not tx.execute("SELECT 1 FROM barcodes WHERE variant_id=?", (vid,)).fetchone()
        tx.execute("INSERT INTO barcodes VALUES (?,?,?,'INTERNAL','CODE128',?,'ACTIVE',?,?)",
                   (new_id(), vid, field(f, "barcode"), int(primary), now(), now()))


def product_values(tx, f, raw):
    require(f, raw, "product_name", "category_id")
    sub, cat = field(f, "subcategory_id"), field(f, "category_id")
    if sub and not raw and not tx.execute(
            "SELECT 1 FROM subcategories WHERE subcategory_id=? AND category_id=?", (sub, cat)).fetchone():
        raise ValueError("That subcategory does not belong to the selected category")
    return [field(f, "product_name"), field(f, "product_code"), field(f, "description"), cat, sub,
            field(f, "brand_id"), field(f, "status") or "ACTIVE", now()]


def options():
    conn = db.get_db()
    q = lambda sql: [tuple(r) for r in conn.execute(sql)]
    return {
        "categories": q("SELECT category_id, category_name FROM categories ORDER BY 2"),
        "subcategories": q("SELECT s.subcategory_id, c.category_name || ' / ' || s.subcategory_name FROM subcategories s "
                           "JOIN categories c USING(category_id) ORDER BY 2"),
        "brands": q("SELECT brand_id, brand_name FROM brands ORDER BY 2"),
        "units": q("SELECT unit_id, unit_name FROM units_of_measurement ORDER BY 2"),
    }


@bp.route("")
def index():
    a = request.args
    sorts = {"name": "p.product_name COLLATE NOCASE", "newest": "p.created_at DESC", "price": "price"}
    where, params = ["1=1"], []
    if a.get("q"):
        where.append("(p.product_name LIKE ? OR p.product_code LIKE ? OR EXISTS (SELECT 1 FROM product_variants v "
                     "LEFT JOIN barcodes b USING(variant_id) WHERE v.product_id=p.product_id "
                     "AND (v.sku LIKE ? OR b.barcode_value LIKE ?)))")
        params += [f"%{a['q']}%"] * 4
    for key in ("category_id", "status"):
        if a.get(key):
            where.append(f"p.{key}=?")
            params.append(a[key])
    rows = db.get_db().execute(
        "SELECT p.product_id, p.product_name, p.product_code, p.status, c.category_name, "
        "(SELECT COUNT(*) FROM product_variants v WHERE v.product_id=p.product_id) AS variants, "
        "(SELECT MIN(h.selling_price_paise) FROM price_history h JOIN product_variants v USING(variant_id) "
        " WHERE v.product_id=p.product_id AND h.effective_to IS NULL) AS price "
        "FROM products p JOIN categories c USING(category_id) WHERE " + " AND ".join(where)
        + " ORDER BY " + sorts.get(a.get("sort"), sorts["name"]), params).fetchall()
    return render_template("products.html", rows=rows, **options())


@bp.post("/seed")
def seed():
    stamp = now()
    try:
        with db.transaction() as tx:
            start = tx.total_changes
            for i, name, code, dec in [("u-pcs", "Piece", "PCS", 0), ("u-kg", "Kilogram", "KG", 1)]:
                tx.execute("INSERT OR IGNORE INTO units_of_measurement VALUES (?,?,?,?,'ACTIVE',?,?)", (i, name, code, dec, stamp, stamp))
            for i, name, code in [("c-gen", "General", "GEN"), ("c-ele", "Electronics", "ELEC")]:
                tx.execute("INSERT OR IGNORE INTO categories VALUES (?,?,?,NULL,'ACTIVE',?,?)", (i, name, code, stamp, stamp))
                tx.execute("INSERT OR IGNORE INTO subcategories VALUES (?,?,?,?,NULL,'ACTIVE',?,?)",
                           ("s-" + i, i, name + " items", code + "-1", stamp, stamp))
            tx.execute("INSERT OR IGNORE INTO brands VALUES ('b-test','Test Brand',NULL,NULL,NULL,'ACTIVE',?,?)", (stamp, stamp))
            added = tx.total_changes - start
        oplog.record("Add test seed data", True, expected="Missing seed rows added", actual=f"{added} rows added")
        flash(f"Seed data ready. {added} rows added.", "ok")
    except sqlite3.Error as exc:
        oplog.record("Add test seed data", False, error=str(exc))
        flash(f"Seeding failed and was rolled back: {exc}", "error")
    return redirect(url_for(".index"))


@bp.route("/new", methods=["GET", "POST"])
def create():
    if request.method == "POST":
        f, raw, pid = request.form, "raw" in request.form, new_id()

        def work(tx):
            tx.execute("INSERT INTO products (product_name, product_code, description, category_id, subcategory_id, "
                       "brand_id, status, updated_at, product_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       product_values(tx, f, raw) + [pid, now()])
            save_variant(tx, pid, None, f, raw)

        if run("Create product", pid, "Product, default variant and price saved together", work):
            return redirect(url_for(".detail", pid=pid))
    return render_template("product_new.html", **options())


@bp.route("/<pid>", methods=["GET", "POST"])
def detail(pid):
    conn = db.get_db()
    product = conn.execute("SELECT * FROM products WHERE product_id=?", (pid,)).fetchone()
    if not product:
        abort(404)
    if request.method == "POST":
        f, raw = request.form, "raw" in request.form

        def work(tx):
            tx.execute("UPDATE products SET product_name=?, product_code=?, description=?, category_id=?, "
                       "subcategory_id=?, brand_id=?, status=?, updated_at=? WHERE product_id=?",
                       product_values(tx, f, raw) + [pid])

        run("Edit product", pid, "Product fields updated", work)
        return redirect(url_for(".detail", pid=pid))
    history = conn.execute("SELECT v.sku, h.* FROM price_history h JOIN product_variants v USING(variant_id) "
                           "WHERE v.product_id=? ORDER BY h.effective_from DESC", (pid,)).fetchall()
    return render_template("product_detail.html", p=dict(product), history=history,
                           variants=conn.execute(VARIANTS, (pid,)).fetchall(), **options())


@bp.post("/<pid>/variant")
def variant(pid):
    f = request.form
    run("Save variant", pid, "Variant, price and barcode saved together",
        lambda tx: save_variant(tx, pid, f.get("variant_id"), f, "raw" in f))
    return redirect(url_for(".detail", pid=pid))


@bp.post("/<pid>/delete")
def delete(pid):
    def work(tx):
        for table in ("barcodes", "price_history"):
            tx.execute(f"DELETE FROM {table} WHERE variant_id IN "
                       "(SELECT variant_id FROM product_variants WHERE product_id=?)", (pid,))
        tx.execute("DELETE FROM product_variants WHERE product_id=?", (pid,))
        tx.execute("DELETE FROM products WHERE product_id=?", (pid,))

    ok = run("Delete product", pid, "Deleted if unused, otherwise blocked by foreign keys", work)
    return redirect(url_for(".index") if ok else url_for(".detail", pid=pid))
