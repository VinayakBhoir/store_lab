from flask import render_template


def not_found(error):
    return render_template("404.html"), 404


def register_error_handlers(app):
    app.register_error_handler(404, not_found)