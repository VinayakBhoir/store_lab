"""Operation log, kept in its own SQLite file so your schema stays unchanged.
A separate file also means failed (rolled back) operations are still recorded."""
import os
import sqlite3
from datetime import datetime

import config

LOG_PATH = os.path.join(os.path.dirname(config.DB_PATH), "testlog.db")


def _connect():
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    conn = sqlite3.connect(LOG_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS operation_log ("
        "id INTEGER PRIMARY KEY, at TEXT, operation TEXT, input TEXT, expected TEXT, "
        "actual TEXT, changes TEXT, success INTEGER, error TEXT)"
    )
    return conn


def record(operation, success, input="", expected="", actual="", changes="", error=""):
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO operation_log (at, operation, input, expected, actual, "
                "changes, success, error) VALUES (?,?,?,?,?,?,?,?)",
                (datetime.now().isoformat(" ", "seconds"), operation, input,
                 expected, actual, changes, int(success), error),
            )
    finally:
        conn.close()


def recent(limit=10):
    conn = _connect()
    try:
        return conn.execute(
            "SELECT * FROM operation_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        conn.close()
