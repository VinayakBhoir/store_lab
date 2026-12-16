
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from flask import g

import config


def connect():
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)

    conn = sqlite3.connect(
        config.DB_PATH,
        isolation_level=None,
        timeout=5
    )

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def get_db():
    if "db" not in g:
        g.db = connect()

    return g.db


def close_db(_error=None):
    conn = g.pop("db", None)

    if conn is not None:
        conn.close()


@contextmanager
def transaction():
    """Commit all statements together or roll back on failure."""

    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")

    try:
        yield conn
        conn.execute("COMMIT")

    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def import_schema():
    with open(config.SCHEMA_PATH, encoding="utf-8-sig") as f:
        script = f.read()

    conn = get_db()

    try:
        conn.executescript("BEGIN;\n" + script + "\n;COMMIT;")

    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def table_names():
    rows = get_db().execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
        AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    )

    return [row["name"] for row in rows]


def backup():
    os.makedirs(config.BACKUP_DIR, exist_ok=True)

    name = f"store_lab_{datetime.now():%Y%m%d_%H%M%S}.db"

    target = sqlite3.connect(
        os.path.join(config.BACKUP_DIR, name)
    )

    try:
        get_db().backup(target)
    finally:
        target.close()

    return name
