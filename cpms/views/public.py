"""Login and the pages every user, or a visitor without an account, can open."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from ..controllers.auth import LoginError
from ..models import Permission
from .web import attempt, cpms, qr_image, requires

blueprint = Blueprint("public", __name__)


@blueprint.get("/")
@requires()
def home():
    """Send each role to the page it works with most."""
    if g.user.has_permission(Permission.USE_MEMBER_SERVICES):
        return redirect(url_for("member.dashboard"))
    if g.user.has_permission(Permission.OPERATE_GATES):
        return redirect(url_for("security.gates"))
    return redirect(url_for("admin.permits"))


@blueprint.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("public.home"))
    if request.method == "POST":
        email, password = request.form.get("email", ""), request.form.get("password", "")
        try:
            user = cpms().auth.login(email, password)
        except LoginError as error:
            flash(str(error), "error")
            return render_template("login.html"), 401
        session.clear()
        session["user_id"] = user.user_id
        return redirect(url_for("public.home"))
    return render_template("login.html")


@blueprint.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("public.login"))


@blueprint.get("/availability")
@requires()
def availability():
    return render_template("availability.html", zones=cpms().gates.get_zone_availability())


@blueprint.get("/availability.json")
@requires()
def availability_data():
    """Polled by the availability page every 3 seconds (FR8 allows 5)."""
    return {
        zone.zone_id: {
            "free": zone.get_available_spaces(),
            "occupied": zone.occupied_count,
            "percent": zone.occupancy_percent,
        }
        for zone in cpms().gates.get_zone_availability()
    }


@blueprint.get("/notifications")
@requires()
def notifications():
    return render_template("notifications.html", inbox=cpms().auth.read_inbox(g.user.user_id))


@blueprint.route("/profile", methods=["GET", "POST"])
@requires()
def profile():
    if request.method == "POST" and attempt(
        lambda: cpms().auth.update_contact(
            g.user.user_id, request.form.get("contact_email", ""), request.form.get("phone", "")
        ),
        "Contact details saved.",
    ):
        return redirect(url_for("public.profile"))
    return render_template("profile.html")


@blueprint.get("/pass/<qr_code>")
def visitor_pass(qr_code: str):
    """The page behind the link in the visitor's SMS."""
    found = cpms().visitors.get_public_pass(qr_code)
    return render_template("visitor_pass.html", visitor_pass=found, qr=qr_image(found.qr_code))
