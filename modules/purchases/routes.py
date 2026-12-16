from flask import Blueprint, abort, redirect, render_template, request, url_for

from core.tx_runner import run_transaction
from modules.purchases import repository, service
from modules.purchases.service import ACTIONS

bp = Blueprint("purchases", __name__, url_prefix="/module/purchases")


def run(operation, work):
    return run_transaction(operation, work, repository.snapshot)

@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        pid = run("Create purchase order", service.create_order)
        return redirect(url_for(".detail", pid=pid) if pid else url_for(".index"))
    status = request.args.get("status", "")
    return render_template(
        "purchases.html", rows=repository.search_orders(status), status=status,
        suppliers=repository.active_suppliers(),
        variants=repository.variant_options())


@bp.route("/<pid>")
def detail(pid):
    order = repository.get_order_with_supplier(pid)
    if not order:
        abort(404)
    receipts, invoices = repository.order_documents(pid)
    return render_template("purchase_detail.html", o=order, lines=repository.order_lines(pid),
                           receipts=receipts, invoices=invoices)


@bp.post("/<pid>/<action>")
def act(pid, action):
    order = repository.get_order(pid)
    if not order or action not in ACTIONS:
        abort(404)
    label, work = ACTIONS[action]
    run(label, lambda tx, f, raw: work(tx, f, raw, order))
    return redirect(url_for(".detail", pid=pid))