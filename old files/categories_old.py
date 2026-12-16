import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from core import db
from core import oplog
from products_old import field, new_id, now, require

bp = Blueprint("categories", __name__, url_prefix="/module/categories")


def snapshot():
    conn, out = db.get_db(), {}
    for label, key, sql in [
        ("category", "category_id", "SELECT category_id, category_name, category_code, description, status FROM categories"),
        ("subcategory", "subcategory_id", "SELECT subcategory_id, category_id, subcategory_name, subcategory_code, description, status FROM subcategories"),
        ("product", "product_id", "SELECT product_id, category_id, subcategory_id FROM products"),
    ]:
        for row in conn.execute(sql):
            for col in row.keys():
                if col != key:
                    out[f"{label} {row[key][:8]} {col}"] = row[col]
    return out


def run(operation, expected, work):
    data = {k: v for k, v in request.form.items() if v}
    before, error = snapshot(), ""
    try:
        with db.transaction() as tx:
            work(tx)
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


def save(tx, kind, table, row_id, parent=None):
    """Create or update a category or subcategory. kind is also the column prefix."""
    f, raw = request.form, "raw" in request.form
    require(f, raw, "name", "code")
    values = {f"{kind}_name": field(f, "name"), f"{kind}_code": field(f, "code"),
              "description": field(f, "description"), "status": field(f, "status") or "ACTIVE",
              "updated_at": now()}
    if parent is not None:
        values["category_id"] = parent
    if not raw:
        # the database UNIQUE rules are case-sensitive; the app is stricter
        scope, extra = ("AND category_id=?", [parent]) if parent else ("", [])
        for col in (f"{kind}_name", f"{kind}_code"):
            if tx.execute(f"SELECT 1 FROM {table} WHERE lower({col})=lower(?) AND {kind}_id IS NOT ? {scope}",
                          [values[col], row_id] + extra).fetchone():
                raise ValueError(f"'{values[col]}' is already used (ignoring letter case)")
    if row_id:
        sets = ", ".join(f"{c}=?" for c in values)
        if tx.execute(f"UPDATE {table} SET {sets} WHERE {kind}_id=?", [*values.values(), row_id]).rowcount != 1:
            raise ValueError("Record not found")
    else:
        values.update({f"{kind}_id": new_id(), "created_at": now()})
        tx.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                   list(values.values()))


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        run("Create category", "One category added",
            lambda tx: save(tx, "category", "categories", None))
        return redirect(url_for(".index"))
    q = request.args.get("q", "")
    rows = db.get_db().execute(
        "SELECT c.*, (SELECT COUNT(*) FROM subcategories s WHERE s.category_id=c.category_id) AS subs, "
        "(SELECT COUNT(*) FROM products p WHERE p.category_id=c.category_id) AS products "
        "FROM categories c WHERE COALESCE(c.category_name,'') LIKE ? OR COALESCE(c.category_code,'') LIKE ? "
        "ORDER BY c.category_name", (f"%{q}%", f"%{q}%")).fetchall()
    return render_template("categories.html", rows=rows, q=q)


@bp.route("/<cid>", methods=["GET", "POST"])
def detail(cid):
    conn = db.get_db()
    category = conn.execute("SELECT * FROM categories WHERE category_id=?", (cid,)).fetchone()
    if not category:
        abort(404)
    if request.method == "POST":
        run("Edit category", "Category updated", lambda tx: save(tx, "category", "categories", cid))
        return redirect(url_for(".detail", cid=cid))
    sub = request.args.get("sub", "")
    products = conn.execute(
        "SELECT p.product_id, p.product_name, p.status, s.subcategory_name FROM products p "
        "LEFT JOIN subcategories s ON s.subcategory_id=p.subcategory_id "
        "WHERE p.category_id=? AND (?='' OR p.subcategory_id=?) ORDER BY p.product_name",
        (cid, sub, sub)).fetchall()
    return render_template(
        "category_detail.html", c=category, products=products, sub=sub,
        subs=conn.execute("SELECT * FROM subcategories WHERE category_id=? ORDER BY subcategory_name", (cid,)).fetchall(),
        categories=conn.execute("SELECT category_id, category_name FROM categories ORDER BY 2").fetchall(),
        others=conn.execute("SELECT product_id, product_name FROM products ORDER BY 2").fetchall())


@bp.post("/<cid>/subcategory")
def subcategory(cid):
    sid = request.form.get("subcategory_id") or None
    parent = request.form.get("parent") or cid
    run("Save subcategory", "Subcategory saved; moving one that has products is blocked",
        lambda tx: save(tx, "subcategory", "subcategories", sid, parent))
    return redirect(url_for(".detail", cid=cid))


@bp.post("/<cid>/assign")
def assign(cid):
    f, raw = request.form, "raw" in request.form

    def work(tx):
        require(f, raw, "product_id")
        sid = field(f, "sub_id")
        if not raw:
            if not tx.execute("SELECT 1 FROM categories WHERE category_id=? AND status='ACTIVE'", (cid,)).fetchone():
                raise ValueError("Products cannot be assigned to an inactive category")
            if sid and not tx.execute("SELECT 1 FROM subcategories WHERE subcategory_id=? AND category_id=? "
                                      "AND status='ACTIVE'", (sid, cid)).fetchone():
                raise ValueError("Choose an active subcategory of this category")
        done = tx.execute("UPDATE products SET category_id=?, subcategory_id=?, updated_at=? WHERE product_id=?",
                          (cid, sid, now(), field(f, "product_id")))
        if done.rowcount != 1:
            raise ValueError("Product not found")

    run("Assign product to category", "Product moved to this category", work)
    return redirect(url_for(".detail", cid=cid))


@bp.post("/<cid>/delete")
def delete(cid):
    sid = request.form.get("subcategory_id")
    table, column, row_id = (("subcategories", "subcategory_id", sid) if sid
                             else ("categories", "category_id", cid))
    ok = run(f"Delete from {table}", "Deleted if unused, otherwise blocked by foreign keys",
             lambda tx: tx.execute(f"DELETE FROM {table} WHERE {column}=?", (row_id,)))
    return redirect(url_for(".index") if ok and not sid else url_for(".detail", cid=cid))
