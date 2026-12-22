"""Transactional sample-data loader for the Store Lab database."""
import re
import sqlite3
from pathlib import Path

import config
from core import db


def _iter_sql_statements(script):
    """Yield complete SQL statements, excluding transaction/PRAGMA wrappers.

    The loader owns the transaction so a foreign-key check can run before
    commit and any failure can roll the entire seed operation back.
    """
    buffer = []

    for line in script.splitlines():
        stripped = line.strip()
        upper = stripped.upper()

        if upper in {"PRAGMA FOREIGN_KEYS = ON;", "BEGIN TRANSACTION;", "BEGIN;"}:
            continue
        if upper in {"COMMIT;", "END;"}:
            continue

        buffer.append(line)
        candidate = "\n".join(buffer)

        if sqlite3.complete_statement(candidate):
            statement = candidate.strip()
            buffer = []
            if statement:
                yield statement

    remainder = "\n".join(buffer).strip()
    if remainder:
        raise sqlite3.OperationalError(
            "Seed SQL ends with an incomplete statement."
        )


def seed_sample_data():
    """Insert sample data atomically; return the number of changed rows."""
    seed_path = Path(config.BASE_DIR) / "database" / "sample_seed_data.sql"

    if not seed_path.is_file():
        raise FileNotFoundError(f"Seed SQL file not found: {seed_path}")

    names = db.table_names()
    if len(names) != config.EXPECTED_TABLES:
        raise RuntimeError(
            f"Expected {config.EXPECTED_TABLES} tables, found {len(names)}. "
            "Import the schema before loading sample data."
        )

    script = seed_path.read_text(encoding="utf-8-sig")
    conn = db.get_db()
    changes_before = conn.total_changes

    with db.transaction() as tx:
        for statement in _iter_sql_statements(script):
            try:
                tx.execute(statement)

            except sqlite3.IntegrityError as exc:
                m = re.match(
                    r'\s*INSERT\s+(?:OR\s+\w+\s+)?INTO\s+["`\[]?(\w+)',
                    statement, re.IGNORECASE
                )
                table = m.group(1) if m else "unknown"

                raise sqlite3.IntegrityError(
                    f"{exc} | Failed table: {table} | "
                    f"SQL: {statement[:1000]}"
                ) from exc

        violations = tx.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            preview = [tuple(row) for row in violations[:5]]
            raise sqlite3.IntegrityError(
                f"Foreign-key check failed ({len(violations)} violations): "
                f"{preview}"
            )

        integrity = tx.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise sqlite3.DatabaseError(
                f"SQLite integrity check failed: {integrity}"
            )

    return conn.total_changes - changes_before
