from flask import Blueprint, render_template

from core import oplog
from modules.dashboard import repository

bp = Blueprint("dashboard", __name__)


# Registered on the whole app (not just this blueprint), so every template can use |rupees.
@bp.app_template_filter("rupees")
def rupees(paise):
    paise = int(paise or 0)
    whole, part = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}₹{whole:,}.{part:02d}"


@bp.route("/module/dashboard")
def show():
    if not repository.is_ready():
        return render_template("dashboard.html", ready=False, log=oplog.recent())
    data = repository.dashboard_data()
    return render_template("dashboard.html", ready=True, log=oplog.recent(), **data)