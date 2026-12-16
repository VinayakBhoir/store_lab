import sqlite3

from flask import Blueprint, flash, redirect, render_template, request, url_for

from core import db, oplog
from modules.inventory import repository, service
from modules.inventory.service import ACTIONS

bp = Blueprint("inventory", __name__, url_prefix="/module/inventory")


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        f = request.form
        vid, label = f.get("variant_id"), ACTIONS.get(f.get("action"), ("Unknown",))[0]
        before, error = repository.snapshot(vid), ""
        try:
            with db.transaction() as tx:
                service.apply(tx, f, "raw" in f)
        except (sqlite3.Error, ValueError, KeyError, OverflowError) as exc:
            error = f"{type(exc).__name__}: {exc}"
        after = repository.snapshot(vid)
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
    return render_template("inventory.html", rows=repository.search_stock(q, low),
                           variants=repository.variant_options(), actions=ACTIONS, q=q, low=low)


@bp.route("/history")
def history():
    vid, kind = request.args.get("variant", ""), request.args.get("type", "")
    return render_template("stock_history.html", rows=repository.movement_history(vid, kind),
                           kinds=repository.movement_kinds(), vid=vid, kind=kind)