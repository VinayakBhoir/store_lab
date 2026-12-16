from flask import Blueprint, redirect, render_template, request, url_for

from core import db
from core.finance_log import run
from modules.returns import repository, service
from modules.returns.service import ACTIONS

bp = Blueprint("returns", __name__, url_prefix="/module/returns")


@bp.route("")
def index():
    conn = db.get_db()
    sid = request.args.get("sale", "")
    return render_template(
        "returns.html", sid=sid,
        sales=repository.open_sales(),
        items=repository.sale_items(sid),
        can_refund=service.refundable(conn, sid),
        returns=[(r, service.refundable(conn, r["original_sale_id"])) for r in repository.recent_returns()],
        refunds=repository.recent_refunds(),
        methods=repository.active_methods())


@bp.post("/<action>")
def act(action):
    label, work = ACTIONS.get(action, ACTIONS["create"])
    run(label, work)
    return redirect(url_for(".index", sale=request.form.get("sale_id", "")))