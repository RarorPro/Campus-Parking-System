"""Pages of security officers: gate console, violations and walk-in visitors."""
from flask import Blueprint, current_app, g, redirect, render_template, request, url_for

from ..models import CredentialType, GateDirection, Permission, ViolationType
from .web import attempt, cpms, read_choice, requires

blueprint = Blueprint("security", __name__, url_prefix="/security")


@blueprint.get("/gates")
@requires(Permission.OPERATE_GATES)
def gates():
    """Gate console. The scan form stands in for the gate hardware (A6)."""
    officer_id = g.user.user_id
    return render_template(
        "security/gates.html",
        gates=cpms().gates.list_gates(officer_id),
        zones={zone.zone_id: zone for zone in cpms().gates.get_zone_availability()},
        sessions=cpms().gates.list_open_sessions(officer_id),
        events=cpms().gates.list_recent_events(officer_id),
        now=cpms().clock.now(),
    )


@blueprint.post("/gates/<gate_id>/scan")
@requires(Permission.OPERATE_GATES)
def scan(gate_id: str):
    def process():
        credential_type = read_choice(
            CredentialType, request.form.get("credential_type"), "credential type"
        )
        is_exit = request.form.get("direction") == GateDirection.EXIT.value
        handle = cpms().gates.process_exit if is_exit else cpms().gates.process_entry
        return handle(gate_id, request.form.get("credential", ""), credential_type)

    attempt(process, lambda decision: f"{decision.result.label}: {decision.message}", "info")
    return redirect(url_for("security.gates", _anchor=gate_id))


@blueprint.post("/gates/<gate_id>/mode")
@requires(Permission.OPERATE_GATES)
def set_gate_mode(gate_id: str):
    is_manual = request.form.get("mode") == "manual"
    attempt(
        lambda: cpms().gates.set_manual_mode(gate_id, g.user.user_id, is_manual),
        "Gate switched to manual mode." if is_manual else "Gate is online again.",
    )
    return redirect(url_for("security.gates", _anchor=gate_id))


@blueprint.post("/gates/<gate_id>/override")
@requires(Permission.OPERATE_GATES)
def override(gate_id: str):
    attempt(
        lambda: cpms().gates.manual_override(
            gate_id, g.user.user_id, request.form.get("plate", ""), request.form.get("reason", "")
        ),
        "Barrier opened. The override was written to the audit log.",
    )
    return redirect(url_for("security.gates", _anchor=gate_id))


@blueprint.post("/sessions/<session_id>/close")
@requires(Permission.OPERATE_GATES)
def close_session(session_id: str):
    attempt(
        lambda: cpms().gates.close_session(session_id, g.user.user_id), "Parking session closed."
    )
    return redirect(url_for("security.gates"))


@blueprint.route("/violations", methods=["GET", "POST"])
@requires(Permission.RECORD_VIOLATION)
def violations():
    form = request.form
    evidence = current_app.extensions["evidence"]
    photo_name = None

    def record():
        nonlocal photo_name
        violation_type = read_choice(ViolationType, form.get("type"), "violation type")
        photo = request.files.get("photo")
        photo_name = evidence.save(photo.read()) if photo else None
        return cpms().enforcement.record_violation(
            g.user.user_id,
            form.get("plate", ""),
            violation_type,
            form.get("location", ""),
            evidence_photo=photo_name,
            is_duplicate_confirmed="confirm" in form,
        )

    def describe(violation) -> str:
        if violation.needs_follow_up:
            return "Violation recorded. The plate is unknown, so it is flagged for follow-up."
        return "Violation recorded. The responsible member was fined and notified."

    if request.method == "POST":
        if attempt(record, describe):
            return redirect(url_for("security.violations"))
        evidence.discard(photo_name)
    return render_template(
        "security/violations.html",
        violations=cpms().enforcement.list_recent_violations(g.user.user_id),
        violation_types=ViolationType,
    )


@blueprint.route("/walk-ins", methods=["GET", "POST"])
@requires(Permission.REGISTER_WALK_IN)
def walk_in():
    form = request.form
    created = None

    def register():
        nonlocal created
        created = cpms().visitors.register_walk_in(
            g.user.user_id,
            form.get("host_id", ""),
            form.get("name", ""),
            form.get("phone", ""),
            form.get("plate", ""),
            form.get("purpose", ""),
        )

    if request.method == "POST" and attempt(register, "Visitor registered for today."):
        return redirect(url_for("public.visitor_pass", qr_code=created.qr_code))
    return render_template("security/walk_in.html")
