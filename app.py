import secrets
import sqlite3

from flask import Flask, abort, flash, redirect, render_template, request, url_for

import config
from core import db
from core import oplog

from dashboard_old import bp as dashboard_bp
from products_old import bp as products_bp
from categories_old import bp as categories_bp
from suppliers_old import bp as suppliers_bp
from inventory_old import bp as inventory_bp
from purchases_old import bp as purchases_bp
from customers_old import bp as customers_bp
from sales_old import bp as sales_bp
from payments_old import bp as payments_bp
from returns_old import bp as returns_bp
from modules.database_tools import seed as database_seed
from modules.database_tools import routes as database_routes




# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)
app.config["SECRET_KEY"] = secrets.token_hex(16)

app.teardown_appcontext(db.close_db)

database_routes.register_routes(app)


# --------------------------------------------------
# REGISTER BLUEPRINTS
# --------------------------------------------------

app.register_blueprint(dashboard_bp)
app.register_blueprint(products_bp)
app.register_blueprint(categories_bp)
app.register_blueprint(suppliers_bp)
app.register_blueprint(inventory_bp)
app.register_blueprint(purchases_bp)
app.register_blueprint(customers_bp)
app.register_blueprint(sales_bp)
app.register_blueprint(payments_bp)
app.register_blueprint(returns_bp)


# --------------------------------------------------
# APPLICATION MODULES
# slug: (title, development stage)
# --------------------------------------------------

MODULES = {
    "dashboard": ("Dashboard", 2),
    "products": ("Products", 3),
    "categories": ("Categories", 4),
    "suppliers": ("Suppliers", 5),
    "inventory": ("Inventory", 6),
    "purchases": ("Purchases", 7),
    "customers": ("Customers", 8),
    "sales": ("Sales", 9),
    "payments": ("Payments", 10),
    "returns": ("Returns and refunds", 11),
    "testing": ("Workflow tests", 12),
}


# --------------------------------------------------
# GLOBAL TEMPLATE CONTEXT
# --------------------------------------------------

@app.context_processor
def inject_nav():
    return {"modules": MODULES}


# --------------------------------------------------
# HOME / DATABASE STATUS
# --------------------------------------------------

@app.route("/")
def home():
    tables = db.table_names()
    conn = db.get_db()

    status = {
        "tables": len(tables),
        "expected": config.EXPECTED_TABLES,

        "indexes": conn.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'index'
            AND name LIKE 'idx_%'
            """
        ).fetchone()[0],

        "foreign_keys": conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0],

        "integrity": [
            r[0] for r in conn.execute("PRAGMA integrity_check")
        ],

        "violations": [
            tuple(r)
            for r in conn.execute("PRAGMA foreign_key_check")
        ] if tables else [],
    }

    return render_template(
        "home.html",
        status=status,
        db_path=config.DB_PATH
    )


# --------------------------------------------------
# DATABASE SCHEMA IMPORT
# --------------------------------------------------

@app.post("/database/import")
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

@app.post("/database/backup")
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


# seed
@app.post("/database/seed")
def seed_sample_data():
    try:
        # Create a recoverable copy before changing the store database.
        backup_name = db.backup()

        changed_rows = database_seed.seed_sample_data()

        oplog.record(
            "Load sample data",
            True,
            input="database/sample_seed_data.sql",
            expected=f"Sample data loaded; {config.EXPECTED_TABLES} tables checked",
            actual=f"{changed_rows} rows inserted or changed",
            changes=f"Backup created: {backup_name}"
        )

        flash(
            f"Sample data loaded successfully. {changed_rows} rows changed. "
            f"Backup: backups/{backup_name}",
            "ok"
        )

    except Exception as exc:
        oplog.record(
            "Load sample data",
            False,
            input="database/sample_seed_data.sql",
            expected="Sample data loaded with no integrity or foreign-key errors",
            actual="Seed operation failed",
            changes="Database transaction rolled back if it had started",
            error=str(exc)
        )
        flash(f"Sample-data import failed: {exc}", "error")

    return redirect(url_for("home"))



# --------------------------------------------------
# DATABASE TABLE INSPECTOR
# --------------------------------------------------

@app.route("/database/tables")
def tables():
    conn = db.get_db()
    names = db.table_names()

    selected = request.args.get("name")

    columns = []
    foreign_keys = []
    rows = []

    if selected:
        # Only accept existing database table names.
        if selected not in names:
            abort(404)

        columns = conn.execute(
            f'PRAGMA table_info("{selected}")'
        ).fetchall()

        foreign_keys = conn.execute(
            f'PRAGMA foreign_key_list("{selected}")'
        ).fetchall()

        rows = conn.execute(
            f'SELECT * FROM "{selected}" LIMIT 100'
        ).fetchall()

    return render_template(
        "tables.html",
        names=names,
        selected=selected,
        columns=columns,
        foreign_keys=foreign_keys,
        rows=rows
    )


# --------------------------------------------------
# MODULE LANDING PAGES
# --------------------------------------------------

@app.route("/module/<slug>")
def module(slug):
    if slug not in MODULES:
        abort(404)

    title, stage = MODULES[slug]

    return render_template(
        "module.html",
        title=title,
        stage=stage
    )


# --------------------------------------------------
# ERROR HANDLER
# --------------------------------------------------

@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


# --------------------------------------------------
# APPLICATION START
# --------------------------------------------------

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
