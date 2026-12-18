"""Helpers shared by all routes: login, permissions, CSRF and form parsing."""
import hmac
import secrets
from collections.abc import Callable
from datetime import date
from enum import Enum
from functools import wraps
from typing import Any

import segno
from flask import Flask, abort, current_app, flash, g, redirect, request, session, url_for

from ..container import Container
from ..errors import AuthorizationError, ConfirmationRequiredError, CpmsError, ValidationError
from ..models import Permission


def cpms() -> Container:
    """The controllers of the running application."""
    return current_app.extensions["cpms"]


def requires(permission: Permission | None = None) -> Callable:
    """Route decorator: the user must be logged in and hold the permission (RBAC)."""

    def decorate(view: Callable) -> Callable:
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("public.login"))
            if permission and not g.user.has_permission(permission):
                raise AuthorizationError("You are not authorised to open this page.")
            return view(*args, **kwargs)

        return wrapper

    return decorate


def attempt(
    action: Callable[[], Any], success: str | Callable[[Any], str], category: str = "success"
) -> bool:
    """Run a controller action and show its outcome. Returns whether it succeeded.

    `success` is the message, or a function that builds it from the result.
    """
    try:
        result = action()
    except AuthorizationError:
        raise
    except ConfirmationRequiredError as error:
        g.confirmation = str(error)
        return False
    except CpmsError as error:
        flash(str(error), "error")
        return False
    flash(success(result) if callable(success) else success, category)
    return True


# --- form parsing --------------------------------------------------------


def read_number(name: str, label: str, kind: type = int) -> int | float:
    try:
        return kind(request.form.get(name, "").strip())
    except ValueError:
        raise ValidationError(f"{label} must be a number.") from None


def read_date(value: str | None, label: str) -> date:
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        raise ValidationError(f"{label} is not a valid date.") from None


def read_choice(choices: type[Enum], value: str | None, label: str) -> Any:
    try:
        return choices(value)
    except ValueError:
        raise ValidationError(f"Choose a {label}.") from None


def qr_image(code: str) -> str:
    """The QR code as an SVG data URI for an <img> element."""
    return segno.make(code, error="m").svg_data_uri(scale=6, border=2)


# --- request hooks -------------------------------------------------------


def install(app: Flask) -> None:
    @app.before_request
    def prepare_request():
        g.user = None
        g.confirmation = None
        if request.endpoint == "static":
            return
        cpms().maintenance.run_if_due()
        if request.blueprint == "api":
            return
        g.user = cpms().auth.find_user(session.get("user_id"))
        if request.method == "POST":
            _check_csrf_token()

    @app.after_request
    def add_security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.context_processor
    def add_template_values():
        return {
            "user": g.get("user"),
            "confirmation": g.get("confirmation"),
            "csrf_token": _get_csrf_token,
            "unread": cpms().auth.count_unread(g.user.user_id) if g.get("user") else 0,
            "today": cpms().clock.today(),
            "is_demo": current_app.config["DEMO_MODE"],
            "Permission": Permission,
        }


def _get_csrf_token() -> str:
    return session.setdefault("csrf_token", secrets.token_urlsafe(32))


def _check_csrf_token() -> None:
    expected = session.get("csrf_token", "")
    received = request.form.get("csrf_token", "")
    if not expected or not hmac.compare_digest(expected.encode(), received.encode()):
        abort(400, "The form has expired. Go back, reload the page and try again.")
