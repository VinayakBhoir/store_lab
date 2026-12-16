from flask import abort, render_template

import config
from core.navigation import MODULES
from modules.home import service


# --------------------------------------------------
# HOME / DATABASE STATUS
# --------------------------------------------------

def home():
    status = service.get_database_status()

    return render_template(
        "home.html",
        status=status,
        db_path=config.DB_PATH
    )


# --------------------------------------------------
# MODULE LANDING PAGES
# --------------------------------------------------

def module(slug):
    if slug not in MODULES:
        abort(404)

    title, stage = MODULES[slug]

    return render_template(
        "module.html",
        title=title,
        stage=stage
    )


def register_routes(app):
    # Explicit endpoint names keep url_for('home') / url_for('module') working.
    app.add_url_rule("/", endpoint="home", view_func=home)
    app.add_url_rule("/module/<slug>", endpoint="module", view_func=module)