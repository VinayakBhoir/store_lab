import sqlite3

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from core import db, oplog
from modules.testing import service
from modules.testing.workflows import run_workflows

bp = Blueprint("testing", __name__, url_prefix="/module/testing")


@bp.route("")
def index():
    return render_template("testing.html", checks=None, concurrency=None)


@bp.post("/<action>")
def act(action):
    checks = concurrency = flows = None
    try:
        if action == "checks":
            checks = service.run_checks()
            failed = [name for name, rows in checks if rows]
            oplog.record("Integrity checks", not failed, expected="All rules pass",
                         actual=f"{len(checks) - len(failed)} of {len(checks)} passed", error=", ".join(failed))
        elif action == "workflows":
            flows = run_workflows(current_app._get_current_object())
            failed = [x[0] for x in flows if not x[3]]
            oplog.record("Workflow tests", not failed, expected="All steps pass",
                         actual=f"{len(flows) - len(failed)} of {len(flows)} passed", error=", ".join(failed))
        elif action == "concurrency":
            concurrency = service.concurrency_tests()
            oplog.record("Concurrency tests", True, expected="Lock blocks the second writer",
                         actual=" | ".join(x[2] for x in concurrency))
        elif action == "reset":
            if request.form.get("confirm") != "RESET":
                raise ValueError("Type RESET to confirm")
            name = service.reset_data()
            oplog.record("Reset test data", True, expected="All rows removed, schema kept",
                         actual=f"{len(db.table_names())} tables kept, backup {name}")
            flash(f"Test data removed. Backup saved as backups/{name}", "ok")
            return redirect(url_for(".index"))
    except (sqlite3.Error, ValueError, OSError) as exc:
        oplog.record(f"Testing: {action}", False, error=str(exc))
        flash(f"Failed: {exc}", "error")
    return render_template("testing.html", checks=checks, concurrency=concurrency, flows=flows)