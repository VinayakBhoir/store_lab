
"""Write operations for suppliers, their addresses and product mappings.

Each function receives an open transaction (`tx`), the submitted form (`f`)
and the `raw` flag (True when the lab form asks to skip app-level checks).
"""

import re

from core.utils import FORMATS, field, now, number, require, upsert


def save_supplier(tx, f, raw, sid=None):
    require(f, raw, "supplier_name", "supplier_code", "state_code")

    if not raw:
        for name, (pattern, message) in FORMATS.items():
            if field(f, name) and not re.fullmatch(pattern, field(f, name)):
                raise ValueError(message)

    values = {
        k: field(f, k)
        for k in (
            "supplier_code",
            "supplier_name",
            "contact_person",
            "phone",
            "email",
            "gstin",
            "state_code",
        )
    }

    values.update(
        payment_terms_days=number(
            field(f, "payment_terms_days") or "0", raw
        ),
        status=field(f, "status") or "ACTIVE",
        updated_at=now(),
    )

    if not sid:
        values["created_at"] = now()

    upsert(tx, "suppliers", "supplier_id", sid, values)


def add_address(tx, f, raw, sid):
    require(f, raw, "line1", "city", "state", "state_code")

    if not raw and not tx.execute(
        "SELECT 1 FROM suppliers WHERE supplier_id=?", (sid,)
    ).fetchone():
        raise ValueError("Supplier not found")

    default = int("is_default" in f)

    if default and not raw:
        # In raw mode this is skipped on purpose, so the unique index
        # uq_one_default_address_supplier (one default per supplier + address_type)
        # is what rejects a second default.
        tx.execute(
            """
            UPDATE party_addresses
            SET is_default=0
            WHERE supplier_id=?
            """,
            (sid,),
        )

    values = {
        k: field(f, k)
        for k in (
            "address_type",
            "line1",
            "line2",
            "city",
            "state",
            "state_code",
            "postal_code",
        )
    }

    # New schema: one real FK column per party type; exactly one must be set.
    values.update(
        customer_id=None,
        supplier_id=sid,
        is_default=default,
        created_at=now(),
        updated_at=now(),
    )

    upsert(tx, "party_addresses", "address_id", None, values)


def save_mapping(tx, f, raw, sid):
    require(f, raw, "variant_id")

    upsert(
        tx,
        "supplier_variant_mappings",
        "mapping_id",
        field(f, "mapping_id"),
        {
            "supplier_id": sid,
            "variant_id": field(f, "variant_id"),
            "supplier_sku": field(f, "supplier_sku"),
            "last_purchase_cost_paise": number(
                field(f, "cost") or "0", raw, 100
            ),
            "lead_time_days": number(
                field(f, "lead") or "0", raw
            ),
            "updated_at": now(),
        },
    )


def remove_record(tx, raw, sid, address_id, mapping_id):
    """Removes an address, a product mapping, or the supplier itself."""

    if address_id:
        tx.execute(
            "DELETE FROM party_addresses WHERE address_id=? AND supplier_id=?",
            (address_id, sid),
        )

    elif mapping_id:
        tx.execute(
            """
            DELETE FROM supplier_variant_mappings
            WHERE mapping_id=? AND supplier_id=?
            """,
            (mapping_id, sid),
        )

    else:
        if not raw:
            tx.execute(
                """
                DELETE FROM party_addresses
                WHERE supplier_id=?
                """,
                (sid,),
            )

        # In raw mode the addresses are left in place: the foreign key on
        # party_addresses.supplier_id (ON DELETE RESTRICT) now blocks this delete.
        tx.execute(
            "DELETE FROM suppliers WHERE supplier_id=?",
            (sid,),
        )
