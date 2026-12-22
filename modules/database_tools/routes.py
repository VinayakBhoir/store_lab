import sqlite3

from flask import abort, flash, redirect, render_template, request, url_for

import config
from core import db, oplog
from modules.database_tools import service
from modules.database_tools import seed


# --------------------------------------------------
# DATABASE SCHEMA IMPORT
# --------------------------------------------------

def import_schema():
    expected = f"{config.EXPECTED_TABLES} tables"

    try:
        before = len(db.table_names())

        db.import_schema()

        count = len(db.table_names())
        ok = count == config.EXPECTED_TABLES

        oplog.record(
            "Import schema",
            ok,
            input=config.SCHEMA_PATH,
            expected=expected,
            actual=f"{count} tables",
            changes=f"{count - before} tables added"
        )

        flash(
            f"Schema import finished. The database now has "
            f"{count} of {config.EXPECTED_TABLES} expected tables.",
            "ok" if ok else "error"
        )

    except (sqlite3.Error, OSError, UnicodeError) as exc:
        oplog.record(
            "Import schema",
            False,
            input=config.SCHEMA_PATH,
            expected=expected,
            actual="Import did not complete",
            changes="None",
            error=str(exc)
        )

        flash(f"Import failed: {exc}", "error")

    return redirect(url_for("home"))


# --------------------------------------------------
# DATABASE BACKUP
# --------------------------------------------------

def backup():
    try:
        name = db.backup()

        oplog.record(
            "Back up database",
            True,
            expected="Backup file created",
            actual=name
        )

        flash(f"Backup saved: backups/{name}", "ok")

    except (sqlite3.Error, OSError) as exc:
        oplog.record(
            "Back up database",
            False,
            expected="Backup file created",
            error=str(exc)
        )

        flash(f"Backup failed: {exc}", "error")

    return redirect(url_for("home"))


# --------------------------------------------------
# DATABASE TABLE INSPECTOR
# --------------------------------------------------

def tables():
    names = db.table_names()

    selected = request.args.get("name")

    columns = []
    foreign_keys = []
    rows = []

    if selected:
        # Only accept existing database table names.
        if selected not in names:
            abort(404)

        columns, foreign_keys, rows = service.inspect_table(selected)

    return render_template(
        "tables.html",
        names=names,
        selected=selected,
        columns=columns,
        foreign_keys=foreign_keys,
        rows=rows
    )


def register_routes(app):
    app.add_url_rule(
        "/database/import",
        endpoint="import_schema",
        view_func=import_schema,
        methods=["POST"]
    )

    app.add_url_rule(
        "/database/backup",
        endpoint="backup",
        view_func=backup,
        methods=["POST"]
    )

    app.add_url_rule(
        "/database/tables",
        endpoint="tables",
        view_func=tables
    )

    app.add_url_rule(
        "/database/seed",
        endpoint="seed_sample_data",
        view_func=seed_sample_data,
        methods=["POST"]
    )
    
# --------------------------------------------------
# LOAD SAMPLE DATA
# --------------------------------------------------

def seed_sample_data():
    try:
        # Always create a backup before inserting sample data.
        name = db.backup()

        changes = seed.seed_sample_data()

        oplog.record(
            "Load sample data",
            True,
            expected="Sample data inserted with valid foreign keys",
            actual=f"{changes} database changes",
            changes=f"Backup created: {name}"
        )

        flash(
            f"Sample data loaded successfully. "
            f"{changes} database changes. Backup: {name}",
            "ok"
        )

    except (sqlite3.Error, OSError, UnicodeError, RuntimeError) as exc:
        oplog.record(
            "Load sample data",
            False,
            expected="Sample data inserted successfully",
            actual="Seed operation failed",
            error=str(exc)
        )

        flash(f"Sample data loading failed: {exc}", "error")

    return redirect(url_for("home"))