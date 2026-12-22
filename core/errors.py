from flask import render_template
from jinja2 import TemplateNotFound


def not_found(error):
    try:
        return render_template("404.html"), 404
    except TemplateNotFound:
        return "<h1>404 - Page not found</h1><p><a href='/'>Home</a></p>", 404


def register_error_handlers(app):
    app.register_error_handler(404, not_found)