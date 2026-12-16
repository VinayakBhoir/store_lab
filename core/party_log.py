"""Shared 'run in a transaction, re-read, log' wrapper for suppliers and customers."""
import sqlite3

from flask import flash, request

from core import db, oplog


def snapshot():
    conn, out = db.get_db(), {}
    for label, key, table in [("supplier", "supplier_id", "suppliers"),
                              ("customer", "customer_id", "customers"),
                              ("address", "address_id", "party_addresses"),
                              ("mapping", "mapping_id", "supplier_variant_mappings"),
    ]:
        for row in conn.execute(f"SELECT * FROM {table}"):
            for col in row.keys():
                if col not in (key, "created_at", "updated_at"):
                    out[f"{label} {row[key][:8]} {col}"] = row[col]
    return out


def run(operation, expected, work):
    data = {k: v for k, v in request.form.items() if v}
    before, error = snapshot(), ""
    try:
        with db.transaction() as tx:
            work(tx, request.form, "raw" in request.form)
    except (sqlite3.Error, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    after = snapshot()
    changes = "; ".join(f"{k}: {before.get(k)} -> {after.get(k)}"
                        for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k))
    if error:
        actual = "Rolled back, records unchanged" if before == after else "Records CHANGED despite error"
    else:
        actual = "Re-read after commit: " + ("changes found" if changes else "no differences")
    oplog.record(operation, not error, input=str(data), expected=expected,
                 actual=actual, changes=changes or "None", error=error)
    flash(f"{operation} failed. {error}. {actual}." if error else
          f"{operation} succeeded. {changes or 'No values changed.'}", "error" if error else "ok")
    return not error