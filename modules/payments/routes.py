
from flask import Blueprint, abort, redirect, render_template, url_for

from core.finance_log import run
from modules.payments import repository, service
from modules.payments.repository import KINDS


bp = Blueprint("payments", __name__, url_prefix="/module/payments")


@bp.route("")
def index():
    return render_template(
        "payments.html",
        sections=repository.payment_sections(),
        methods=repository.active_methods()
    )


@bp.post("/<kind>")
def create(kind):
    if kind not in KINDS:
        abort(404)

    run(
        f"Record {kind} payment",
        lambda tx, f, raw: service.pay(tx, f, raw, kind)
    )

    return redirect(url_for(".index"))


@bp.post("/<kind>/<pid>/reverse")
def undo(kind, pid):
    if kind not in KINDS:
        abort(404)

    run(
        f"Reverse {kind} payment",
        lambda tx, f, raw: service.reverse(tx, f, raw, kind, pid)
    )

    return redirect(url_for(".index"))
