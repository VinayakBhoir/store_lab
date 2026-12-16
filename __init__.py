
import os

from flask import Flask

import config
from core import db
from core.errors import register_error_handlers
from core.navigation import inject_nav
from modules import register_modules


def create_app():
    app = Flask(
        __name__,
        template_folder=os.path.join(config.BASE_DIR, "templates"),
        static_folder=os.path.join(config.BASE_DIR, "static"),
    )

    app.config["SECRET_KEY"] = os.getenv(
        "SECRET_KEY",
        "dev-secret-key-change-this"
    )

    app.teardown_appcontext(db.close_db)
    app.context_processor(inject_nav)

    register_modules(app)
    register_error_handlers(app)

    return app
