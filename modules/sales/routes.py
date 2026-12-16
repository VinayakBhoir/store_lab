
from flask import Blueprint, abort, redirect, render_template, request, url_for

from core.finance_log import run
from core.utils import new_id
from modules.sales import repository, service


bp = Blueprint("sales", __name__, url_prefix="/module/sales")


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        sid = run("Create sale", service.create_sale)

        return redirect(
            url_for(".detail", sid=sid)
            if sid
            else url_for(".index")
        )

    q = request.args.get("q", "")
    status = request.args.get("status", "")

    return render_template(
        "sales.html",
        rows=repository.search_sales(q, status),
        q=q,
        status=status,
        key=new_id(),
        customers=repository.customer_options(),
        methods=repository.payment_methods(),
        variants=repository.variant_options()
    )


@bp.post("/seed")
def seed():
    run("Add payment seed data", service.seed_payment_data)

    return redirect(url_for(".index"))


@bp.route("/<sid>")
def detail(sid):
    sale = repository.get_sale(sid)

    if not sale:
        abort(404)

    return render_template(
        "sale_detail.html",
        s=sale,
        items=repository.sale_items(sid),
        payments=repository.sale_payments(sid)
    )


@bp.post("/<sid>/cancel")
def cancel(sid):
    if not repository.get_sale(sid):
        abort(404)

    run(
        "Cancel sale",
        lambda tx, f, raw: service.cancel_sale(tx, f, raw, sid)
    )

    return redirect(url_for(".detail", sid=sid))
