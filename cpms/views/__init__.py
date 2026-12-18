"""View layer: HTML pages, JSON for the gates, and the translation of HTTP to controllers.

Routes contain no business rules. They read the form, call one controller
method and show the result.
"""
from flask import Flask, render_template

from ..errors import AuthorizationError, NotFoundError
from . import admin, api, member, public, security, web


def register_views(app: Flask) -> None:
    for module in (public, member, security, admin, api):
        app.register_blueprint(module.blueprint)
    web.install(app)

    def show_error(status: int, title: str, message: str):
        return render_template("error.html", title=title, message=message), status

    @app.errorhandler(AuthorizationError)
    def forbidden(error):
        return show_error(403, "Not authorised", str(error))

    @app.errorhandler(NotFoundError)
    def entity_not_found(error):
        return show_error(404, "Not found", str(error))

    @app.errorhandler(404)
    def page_not_found(error):
        return show_error(404, "Not found", "This page does not exist.")

    @app.errorhandler(413)
    def upload_too_large(error):
        return show_error(413, "File too large", "The photo must be smaller than 5 MB.")
