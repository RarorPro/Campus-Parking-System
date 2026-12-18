"""Pages of students and staff: vehicles, permits, visitors and fines."""
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)

from ..errors import InvalidTransitionError
from ..models import PaymentStatus, Permission
from .web import attempt, cpms, qr_image, read_date, requires

blueprint = Blueprint("member", __name__)
member_only = requires(Permission.USE_MEMBER_SERVICES)


@blueprint.get("/dashboard")
@member_only
def dashboard():
    fines = cpms().enforcement.list_member_fines(g.user.user_id)
    return render_template(
        "member/dashboard.html",
        vehicles=cpms().registration.list_vehicles(g.user.user_id),
        zones=cpms().gates.get_zone_availability(),
        payable_fines=[item for item in fines if item.fine.is_payable],
    )


@blueprint.route("/vehicles/new", methods=["GET", "POST"])
@member_only
def register_vehicle():
    form = request.form
    if request.method == "POST" and attempt(
        lambda: cpms().registration.register_vehicle(
            g.user.user_id,
            form.get("plate", ""),
            form.get("make", ""),
            form.get("model", ""),
            form.get("color", ""),
        ),
        lambda vehicle: f"Vehicle {vehicle.plate_number} registered ({vehicle.vehicle_id}).",
    ):
        return redirect(url_for("member.dashboard"))
    return render_template("member/vehicle_form.html")


@blueprint.post("/vehicles/<vehicle_id>/remove")
@member_only
def remove_vehicle(vehicle_id: str):
    attempt(
        lambda: cpms().registration.remove_vehicle(g.user.user_id, vehicle_id),
        "Vehicle removed.",
    )
    return redirect(url_for("member.dashboard"))


@blueprint.post("/vehicles/<vehicle_id>/permit")
@member_only
def apply_for_permit(vehicle_id: str):
    attempt(
        lambda: cpms().registration.apply_for_permit(g.user.user_id, vehicle_id),
        lambda permit: f"Application {permit.permit_id} submitted. "
        "You will be notified when it is reviewed.",
    )
    return redirect(url_for("member.dashboard"))


@blueprint.get("/permits/<permit_id>")
@member_only
def permit(permit_id: str):
    found = cpms().registration.get_member_permit(g.user.user_id, permit_id)
    return render_template(
        "member/permit.html", permit=found, qr=qr_image(found.qr_code) if found.qr_code else None
    )


@blueprint.route("/visitors", methods=["GET", "POST"])
@member_only
def visitors():
    form = request.form
    if request.method == "POST" and attempt(
        lambda: cpms().visitors.register_visitor(
            g.user.user_id,
            form.get("name", ""),
            form.get("phone", ""),
            form.get("plate", ""),
            read_date(form.get("visit_date"), "The visit date"),
            form.get("purpose", ""),
        ),
        lambda visitor_pass: f"Pass created and sent to {visitor_pass.visitor.phone}.",
    ):
        return redirect(url_for("member.visitors"))
    return render_template(
        "member/visitors.html", passes=cpms().visitors.list_passes(g.user.user_id)
    )


@blueprint.post("/visitors/<pass_id>/cancel")
@member_only
def cancel_visitor(pass_id: str):
    attempt(
        lambda: cpms().visitors.cancel_pass(g.user.user_id, pass_id), "Visitor pass cancelled."
    )
    return redirect(url_for("member.visitors"))


@blueprint.get("/fines")
@member_only
def fines():
    return render_template(
        "member/fines.html", fines=cpms().enforcement.list_member_fines(g.user.user_id)
    )


@blueprint.get("/fines/<fine_id>")
@member_only
def fine(fine_id: str):
    return render_template(
        "member/fine.html", details=cpms().enforcement.get_member_fine(fine_id, g.user.user_id)
    )


@blueprint.post("/fines/<fine_id>/pay")
@member_only
def pay_fine(fine_id: str):
    try:
        payment = cpms().enforcement.pay_fine(
            fine_id, g.user.user_id, request.form.get("card_token", "")
        )
    except InvalidTransitionError as error:
        flash(str(error), "error")
    else:
        if payment.status is PaymentStatus.SUCCESS:
            flash(payment.get_receipt(), "success")
        else:
            flash(f"Payment failed: {payment.failure_reason}. The fine is still unpaid.", "error")
    return redirect(url_for("member.fine", fine_id=fine_id))


@blueprint.post("/fines/<fine_id>/appeal")
@member_only
def appeal_fine(fine_id: str):
    attempt(
        lambda: cpms().enforcement.submit_appeal(
            fine_id, g.user.user_id, request.form.get("reason", "")
        ),
        "Appeal submitted. The due date is paused until it is decided.",
    )
    return redirect(url_for("member.fine", fine_id=fine_id))


@blueprint.get("/violations/<violation_id>/photo")
@requires()
def violation_photo(violation_id: str):
    name = cpms().enforcement.get_evidence_photo(violation_id, g.user.user_id)
    return send_from_directory(current_app.extensions["evidence"].folder.resolve(), name)
