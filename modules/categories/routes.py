import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from core import db, oplog
from modules.categories import repository, service

bp = Blueprint("categories", __name__, url_prefix="/module/categories")


def run(operation, expected, work):
    data = {k: v for k, v in request.form.items() if v}
    before, error = repository.snapshot(), ""
    try:
        with db.transaction() as tx:
            work(tx)
    except (sqlite3.Error, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    after = repository.snapshot()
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


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        run("Create category", "One category added",
            lambda tx: service.save(tx, request.form, "category", "categories", None))
        return redirect(url_for(".index"))
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    return render_template("categories.html",
                           rows=repository.search_categories(q, status), q=q, status=status)


@bp.route("/<cid>", methods=["GET", "POST"])
def detail(cid):
    category = repository.get_category(cid)
    if not category:
        abort(404)
    if request.method == "POST":
        run("Edit category", "Category updated",
            lambda tx: service.save(tx, request.form, "category", "categories", cid))
        return redirect(url_for(".detail", cid=cid))
    sub = request.args.get("sub", "")
    return render_template(
        "category_detail.html", c=category,
        products=repository.products_in_category(cid, sub), sub=sub,
        subs=repository.subcategories_of(cid),
        categories=repository.category_options(),
        others=repository.product_options())


@bp.post("/<cid>/subcategory")
def subcategory(cid):
    sid = request.form.get("subcategory_id") or None
    parent = request.form.get("parent") or cid
    run("Save subcategory", "Subcategory saved; moving one that has products is blocked",
        lambda tx: service.save(tx, request.form, "subcategory", "subcategories", sid, parent))
    return redirect(url_for(".detail", cid=cid))


@bp.post("/<cid>/assign")
def assign(cid):
    run("Assign product to category", "Product moved to this category",
        lambda tx: service.assign_product(tx, request.form, cid))
    return redirect(url_for(".detail", cid=cid))


@bp.post("/<cid>/delete")
def delete(cid):
    sid = request.form.get("subcategory_id")
    table, column, row_id = (("subcategories", "subcategory_id", sid) if sid
                             else ("categories", "category_id", cid))
    ok = run(f"Delete from {table}", "Deleted if unused, otherwise blocked by foreign keys",
             lambda tx: service.delete_record(tx, table, column, row_id))
    return redirect(url_for(".index") if ok and not sid else url_for(".detail", cid=cid))