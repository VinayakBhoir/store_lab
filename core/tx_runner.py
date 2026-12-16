"""Run work in one transaction, compare a before/after snapshot, log and flash the result."""
import sqlite3

from flask import flash, request

from core import db, oplog

DEFAULT_CATCH = (sqlite3.Error, ValueError, TypeError, OverflowError)


def run_transaction(operation, work, snapshot, catch=DEFAULT_CATCH):
    f, raw = request.form, "raw" in request.form
    before, error, result = snapshot(), "", None
    try:
        with db.transaction() as tx:
            result = work(tx, f, raw)
            if "fail" in f:
                raise ValueError("Simulated failure after all writes (rollback test)")
    except catch as exc:
        error, result = f"{type(exc).__name__}: {exc}", None
    after = snapshot()
    changes = "; ".join(f"{k}: {before.get(k)} -> {v}" for k, v in after.items() if before.get(k) != v)
    if error:
        actual = "Rolled back, nothing changed" if before == after else "Data CHANGED despite error"
    else:
        actual = "Re-read after commit: " + (changes or "no differences")
    oplog.record(operation, not error, input=str({k: v for k, v in f.items() if v}),
                 expected="All related records saved together", actual=actual,
                 changes=changes or "None", error=error)
    flash(f"{operation} failed. {error}. {actual}." if error else f"{operation} succeeded. {changes}",
          "error" if error else "ok")
    return result