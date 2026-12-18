"""Pages of the parking administrator."""
from datetime import timedelta

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from ..errors import CpmsError
from ..models import Permission, PermitType, ViolationType
from .web import attempt, cpms, read_choice, read_date, read_number, requires

blueprint = Blueprint("admin", __name__, url_prefix="/admin")


# --- permits and appeals -------------------------------------------------


@blueprint.get("/permits")
@requires(Permission.REVIEW_PERMITS)
def permits():
    return render_template(
        "admin/permits.html",
        pending=cpms().registration.list_pending(g.user.user_id),
        issued=cpms().registration.list_issued(g.user.user_id),
    )


@blueprint.post("/permits/<permit_id>/<action>")
@requires(Permission.REVIEW_PERMITS)
def decide_permit(permit_id: str, action: str):
    registration, admin_id = cpms().registration, g.user.user_id
    reason = request.form.get("reason", "")
    actions = {
        "approve": lambda: registration.review_application(permit_id, admin_id, True),
        "reject": lambda: registration.review_application(permit_id, admin_id, False, reason),
        "suspend": lambda: registration.suspend_permit(permit_id, admin_id, reason),
        "reactivate": lambda: registration.reactivate_permit(permit_id, admin_id),
        "revoke": lambda: registration.revoke_permit(permit_id, admin_id, reason),
    }
    if action not in actions:
        abort(404)
    attempt(actions[action], "Decision saved. The member was notified.")
    return redirect(url_for("admin.permits"))


@blueprint.get("/appeals")
@requires(Permission.DECIDE_APPEALS)
def appeals():
    return render_template(
        "admin/appeals.html", appeals=cpms().enforcement.list_open_appeals(g.user.user_id)
    )


@blueprint.post("/appeals/<fine_id>")
@requires(Permission.DECIDE_APPEALS)
def decide_appeal(fine_id: str):
    is_accepted = request.form.get("decision") == "accept"
    attempt(
        lambda: cpms().enforcement.decide_appeal(fine_id, g.user.user_id, is_accepted),
        "Appeal accepted. The fine is waived." if is_accepted else "Appeal rejected.",
    )
    return redirect(url_for("admin.appeals"))


# --- configuration -------------------------------------------------------


@blueprint.get("/zones")
@requires(Permission.CONFIGURE_PARKING)
def zones():
    return render_template(
        "admin/zones.html",
        zones=cpms().administration.list_zones(g.user.user_id),
        schedule=cpms().administration.get_fine_schedule(g.user.user_id),
    )


@blueprint.route("/zones/new", methods=["GET", "POST"])
@requires(Permission.CONFIGURE_PARKING)
def create_zone():
    if request.method == "POST" and attempt(
        lambda: cpms().administration.create_zone(g.user.user_id, **_read_zone_form()),
        lambda zone: f"{zone.name} created with an entry gate and an exit gate.",
    ):
        return redirect(url_for("admin.zones"))
    return render_template("admin/zone_form.html", zone=None, permit_types=PermitType)


@blueprint.route("/zones/<zone_id>", methods=["GET", "POST"])
@requires(Permission.CONFIGURE_PARKING)
def edit_zone(zone_id: str):
    if request.method == "POST" and attempt(
        lambda: cpms().administration.update_zone(
            g.user.user_id, zone_id, **_read_zone_form(), is_confirmed="confirm" in request.form
        ),
        "Zone saved.",
    ):
        return redirect(url_for("admin.zones"))
    zone = cpms().administration.get_zone(g.user.user_id, zone_id)
    return render_template("admin/zone_form.html", zone=zone, permit_types=PermitType)


@blueprint.post("/fine-schedule")
@requires(Permission.CONFIGURE_PARKING)
def update_fine_schedule():
    attempt(
        lambda: cpms().administration.update_fine_schedule(
            g.user.user_id,
            {kind: read_number(kind.value, kind.label, float) for kind in ViolationType},
        ),
        "Fine schedule saved. It applies to new violations.",
    )
    return redirect(url_for("admin.zones"))


def _read_zone_form() -> dict:
    types = request.form.getlist("permit_types")
    return {
        "name": request.form.get("name", ""),
        "capacity": read_number("capacity", "Capacity"),
        "allowed_permit_types": {read_choice(PermitType, t, "permit type") for t in types},
        "is_visitor_zone": "is_visitor_zone" in request.form,
        "position": (
            float(read_number("position_x", "Map position (east)")),
            float(read_number("position_y", "Map position (north)")),
        ),
    }


# --- reports and oversight -----------------------------------------------


@blueprint.get("/reports")
@requires(Permission.VIEW_REPORTS)
def reports():
    today = cpms().clock.today()
    name = request.args.get("name", "occupancy")
    start = request.args.get("start") or (today - timedelta(days=6)).isoformat()
    end = request.args.get("end") or today.isoformat()
    result = None
    try:
        result = cpms().reports.generate(
            g.user.user_id, name, read_date(start, "The start date"), read_date(end, "The end date")
        )
    except CpmsError as error:
        flash(str(error), "error")
    if result and request.args.get("format") == "csv":
        filename = f"{name}_{result.start}_{result.end}.csv"
        return Response(
            "\ufeff" + result.to_csv(),  # the mark makes Excel read Arabic text correctly
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    return render_template(
        "admin/reports.html",
        reports=cpms().reports.list_reports(),
        name=name,
        start=start,
        end=end,
        result=result,
    )


@blueprint.get("/audit-log")
@requires(Permission.VIEW_AUDIT_LOG)
def audit_log():
    entries, is_intact = cpms().administration.get_audit_log(g.user.user_id)
    return render_template("admin/audit_log.html", entries=entries, is_intact=is_intact)


@blueprint.get("/outbox")
@requires(Permission.VIEW_AUDIT_LOG)
def outbox():
    return render_template(
        "admin/outbox.html", deliveries=cpms().administration.get_outbox(g.user.user_id)
    )


@blueprint.route("/demo-clock", methods=["GET", "POST"])
@requires(Permission.CONFIGURE_PARKING)
def demo_clock():
    if not current_app.config["DEMO_MODE"]:
        abort(404)

    def describe(summary: dict[str, int]) -> str:
        changes = [f"{name} {count}" for name, count in summary.items() if count]
        return f"Clock moved. Daily job: {', '.join(changes) or 'nothing to do'}."

    if request.method == "POST" and attempt(
        lambda: cpms().maintenance.advance_demo_clock(
            g.user.user_id, read_number("days", "Days")
        ),
        describe,
    ):
        return redirect(url_for("admin.demo_clock"))
    return render_template("admin/demo_clock.html", now=cpms().clock.now())
