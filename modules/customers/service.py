"""Write operations for customers and their addresses.

Each function receives an open transaction (`tx`), the submitted form (`f`)
and the `raw` flag (True when the lab form asks to skip app-level checks).
"""
import re

from core.utils import FORMATS, field, now, number, require, upsert


def save_customer(tx, f, raw, cid=None):
    require(f, raw, "customer_name", "customer_code", "state_code")
    limit = number(field(f, "credit_limit") or "0", raw, 100)
    credit = int("credit_enabled" in f)
    if not raw:
        for name, (pattern, message) in FORMATS.items():
            if field(f, name) and not re.fullmatch(pattern, field(f, name)):
                raise ValueError(message)
        if field(f, "gstin") and field(f, "gstin")[:2] != field(f, "state_code"):
            raise ValueError("GSTIN state code does not match the customer's state code")
        if limit and not credit:
            raise ValueError("Enable credit before setting a credit limit")
        if field(f, "phone") and tx.execute("SELECT 1 FROM customers WHERE phone=? AND customer_id IS NOT ?",
                                            (field(f, "phone"), cid)).fetchone():
            raise ValueError("Another customer already has this phone number")
    values = {k: field(f, k) for k in ("customer_code", "customer_name", "phone", "email", "gstin", "state_code")}
    values.update(customer_type=field(f, "customer_type") or "INDIVIDUAL", credit_enabled=credit,
                  credit_limit_paise=limit, status=field(f, "status") or "ACTIVE", updated_at=now())
    if not cid:
        values["created_at"] = now()
    upsert(tx, "customers", "customer_id", cid, values)


def add_address(tx, f, raw, cid):
    require(f, raw, "line1", "city", "state", "state_code")
    default = int("is_default" in f)
    if default and not raw:
        tx.execute("UPDATE party_addresses SET is_default=0 WHERE party_type='CUSTOMER' AND party_id=?", (cid,))
    values = {k: field(f, k) for k in ("address_type", "line1", "line2", "city", "state", "state_code", "postal_code")}
    values.update(party_type="CUSTOMER", party_id=cid, is_default=default, created_at=now(), updated_at=now())
    upsert(tx, "party_addresses", "address_id", None, values)


def remove_record(tx, raw, cid, address_id):
    """Removes one address, or the customer itself."""
    if address_id:
        tx.execute("DELETE FROM party_addresses WHERE address_id=? AND party_id=?", (address_id, cid))
        return
    if not raw:
        tx.execute("DELETE FROM party_addresses WHERE party_type='CUSTOMER' AND party_id=?", (cid,))
    tx.execute("DELETE FROM customers WHERE customer_id=?", (cid,))