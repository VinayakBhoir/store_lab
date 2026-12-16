from flask import Blueprint, abort, redirect, render_template, request, url_for

from core.party_log import run
from modules.customers import repository, service

bp = Blueprint("customers", __name__, url_prefix="/module/customers")


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        run("Create customer", "One customer added", service.save_customer)
        return redirect(url_for(".index"))
    a = request.args
    q, status, kind = a.get("q", ""), a.get("status", ""), a.get("type", "")
    return render_template("customers.html", rows=repository.search_customers(q, status, kind),
                           q=q, status=status, kind=kind)


@bp.route("/<cid>", methods=["GET", "POST"])
def detail(cid):
    customer = repository.get_customer(cid)
    if not customer:
        abort(404)
    if request.method == "POST":
        run("Edit customer", "Customer updated",
            lambda tx, f, raw: service.save_customer(tx, f, raw, cid))
        return redirect(url_for(".detail", cid=cid))
    return render_template("customer_detail.html", c=customer,
                           history=repository.customer_history(cid),
                           addresses=repository.addresses_of(cid))


@bp.post("/<cid>/address")
def address(cid):
    run("Add customer address", "Address added",
        lambda tx, f, raw: service.add_address(tx, f, raw, cid))
    return redirect(url_for(".detail", cid=cid))


@bp.post("/<cid>/remove")
def remove(cid):
    address_id = request.form.get("address_id")
    ok = run("Delete address" if address_id else "Delete customer",
             "Deleted if unused, otherwise blocked by foreign keys",
             lambda tx, f, raw: service.remove_record(tx, raw, cid, address_id))
    return redirect(url_for(".index") if ok and not address_id else url_for(".detail", cid=cid))