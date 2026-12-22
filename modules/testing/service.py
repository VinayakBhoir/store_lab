"""Integrity checks, concurrency tests and test-data reset."""
import os
import sqlite3
import tempfile

from core import db
from modules.payments.service import invoices
from modules.testing import repository


def run_checks():
    conn = db.get_db()
    results = repository.sql_checks()
    bad = []
    for kind in ("customer", "supplier"):
        bad += [(kind, x["number"], x["total"], x["paid"], x["stored"]) for x in invoices(conn, kind)
                if x["stored"] != x["expected"] or x["paid"] > max(x["total"], 0)]
    results.append(("Payments match invoices and are not excessive", bad))
    return results


def concurrency_tests():
    """Two connections on a temporary COPY of the database, so no real data changes."""
    handle, path = tempfile.mkstemp(suffix=".db")
    os.close(handle)
    copy = sqlite3.connect(path)
    db.get_db().backup(copy)
    copy.close()
    a, b = (sqlite3.connect(path, isolation_level=None, timeout=0.3) for _ in range(2))
    try:
        # The copy is throwaway. Clear reserved stock on it so the demo can set saleable_qty to any
        # value: the table rule reserved_qty <= saleable_qty would otherwise reject those writes.
        a.execute("UPDATE stock_balances SET reserved_qty=0")
        row = a.execute("SELECT variant_id, saleable_qty FROM stock_balances WHERE saleable_qty>0").fetchone()
        if not row:
            raise ValueError("Add stock to at least one product first")
        vid, start = row
        read = lambda c: c.execute("SELECT saleable_qty FROM stock_balances WHERE variant_id=?", (vid,)).fetchall()[0][0]
        write = lambda c, q: c.execute("UPDATE stock_balances SET saleable_qty=? WHERE variant_id=?", (q, vid))

        seen_a, seen_b = read(a), read(b)
        write(a, seen_a - start)
        write(b, seen_b - start)
        unsafe = (f"Both sales of {start} units were accepted from stock of {start}; "
                  f"stored balance is {read(a)} (lost update)")

        write(a, start)
        a.execute("BEGIN IMMEDIATE")
        seen_a = read(a)
        try:
            b.execute("BEGIN IMMEDIATE")
            blocked = "Second writer was NOT blocked"
            b.execute("ROLLBACK")
        except sqlite3.OperationalError as exc:
            blocked = f"Second writer was blocked: {exc}"
        write(a, seen_a - start)
        a.execute("COMMIT")
        b.execute("BEGIN IMMEDIATE")
        left = read(b)
        b.execute("ROLLBACK")
        return [("Check then write without a lock", "Shows the risk of overselling", unsafe),
                ("Check then write with BEGIN IMMEDIATE", "Second writer waits or fails",
                 f"{blocked}. On retry it sees {left} units and must refuse the sale")]
    finally:
        a.close()
        b.close()
        os.remove(path)


def reset_data():
    """Delete every row but keep all tables and indexes. A backup is made first."""
    name = db.backup()
    conn = db.get_db()
    conn.execute("PRAGMA foreign_keys = OFF")  # only takes effect outside a transaction
    try:
        with db.transaction() as tx:
            for table in db.table_names():
                tx.execute(f'DELETE FROM "{table}"')
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return name