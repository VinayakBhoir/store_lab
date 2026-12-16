
from flask import Blueprint, abort, redirect, render_template, request, url_for

from core.party_log import run
from modules.suppliers import repository, service


bp = Blueprint(
    "suppliers",
    __name__,
    url_prefix="/module/suppliers"
)


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        run(
            "Create supplier",
            "One supplier added",
            service.save_supplier
        )
        return redirect(url_for(".index"))

    q = request.args.get("q", "")
    status = request.args.get("status", "")

    return render_template(
        "suppliers.html",
        rows=repository.search_suppliers(q, status),
        q=q,
        status=status
    )


@bp.route("/<sid>", methods=["GET", "POST"])
def detail(sid):
    supplier = repository.get_supplier(sid)

    if not supplier:
        abort(404)

    if request.method == "POST":
        run(
            "Edit supplier",
            "Supplier updated",
            lambda tx, f, raw: service.save_supplier(
                tx, f, raw, sid
            )
        )

        return redirect(url_for(".detail", sid=sid))

    return render_template(
        "supplier_detail.html",
        s=supplier,
        history=repository.supplier_history(sid),
        addresses=repository.addresses_of(sid),
        mappings=repository.mappings_of(sid),
        variants=repository.variant_options()
    )


@bp.post("/<sid>/address")
def address(sid):
    run(
        "Add supplier address",
        "Address added",
        lambda tx, f, raw: service.add_address(
            tx, f, raw, sid
        )
    )

    return redirect(url_for(".detail", sid=sid))


@bp.post("/<sid>/mapping")
def mapping(sid):
    run(
        "Save supplier product",
        "One mapping per supplier and variant",
        lambda tx, f, raw: service.save_mapping(
            tx, f, raw, sid
        )
    )

    return redirect(url_for(".detail", sid=sid))


@bp.post("/<sid>/remove")
def remove(sid):
    """Removes an address, a product mapping, or the supplier itself."""

    f = request.form

    address_id = f.get("address_id")
    mapping_id = f.get("mapping_id")

    what = (
        "address"
        if address_id
        else "supplier product"
        if mapping_id
        else "supplier"
    )

    ok = run(
        f"Delete {what}",
        "Deleted if unused, otherwise blocked by foreign keys",
        lambda tx, f, raw: service.remove_record(
            tx, f, raw, sid, address_id, mapping_id
        )
    )

    gone = ok and what == "supplier"

    return redirect(
        url_for(".index")
        if gone
        else url_for(".detail", sid=sid)
    )
