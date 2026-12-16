import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from core import db, oplog
from core.utils import new_id
from modules.products import repository, service

bp = Blueprint("products", __name__, url_prefix="/module/products")


def run(operation, pid, expected, work):
    """Run work in one transaction, then re-read the product to see what changed."""
    conn = db.get_db()
    data = {k: v for k, v in request.form.items() if v}
    before = repository.snapshot(conn, pid)
    error = ""
    try:
        with db.transaction() as tx:
            work(tx)
    except (sqlite3.Error, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    after = repository.snapshot(conn, pid)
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


@bp.route("")
def index():
    rows = repository.search_products(request.args)
    return render_template("products.html", rows=rows, **repository.options())


@bp.post("/seed")
def seed():
    try:
        with db.transaction() as tx:
            added = service.seed_test_data(tx)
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
        if run("Create product", pid, "Product, default variant and price saved together",
               lambda tx: service.create_product(tx, f, raw, pid)):
            return redirect(url_for(".detail", pid=pid))
    return render_template("product_new.html", **repository.options())


@bp.route("/<pid>", methods=["GET", "POST"])
def detail(pid):
    product = repository.get_product(pid)
    if not product:
        abort(404)
    if request.method == "POST":
        f, raw = request.form, "raw" in request.form
        run("Edit product", pid, "Product fields updated",
            lambda tx: service.update_product(tx, f, raw, pid))
        return redirect(url_for(".detail", pid=pid))
    return render_template("product_detail.html", p=dict(product),
                           history=repository.price_history(pid),
                           variants=repository.variants_of(pid), **repository.options())


@bp.post("/<pid>/variant")
def variant(pid):
    f = request.form
    run("Save variant", pid, "Variant, price and barcode saved together",
        lambda tx: service.save_variant(tx, pid, f.get("variant_id"), f, "raw" in f))
    return redirect(url_for(".detail", pid=pid))


@bp.post("/<pid>/delete")
def delete(pid):
    ok = run("Delete product", pid, "Deleted if unused, otherwise blocked by foreign keys",
             lambda tx: service.delete_product(tx, pid))
    return redirect(url_for(".index") if ok else url_for(".detail", pid=pid))