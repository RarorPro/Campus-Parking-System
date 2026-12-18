"""JSON interface for the gate controllers (CON1, A6).

POST /api/gates/<gate_id>/entry   or   /exit
Header: X-Gate-Key: <key>
Body:   {"type": "QR_CODE" | "LICENSE_PLATE", "credential": "..."}
"""
import hmac

from flask import Blueprint, current_app, jsonify, request

from ..errors import NotFoundError
from ..models import CredentialType
from .web import cpms

blueprint = Blueprint("api", __name__, url_prefix="/api")


@blueprint.before_request
def check_gate_key():
    received = request.headers.get("X-Gate-Key", "")
    if not hmac.compare_digest(received.encode(), current_app.config["GATE_API_KEY"].encode()):
        return jsonify(error="Invalid gate key"), 401
    return None


@blueprint.post("/gates/<gate_id>/<any(entry, exit):direction>")
def process_vehicle(gate_id: str, direction: str):
    body = request.get_json(silent=True)
    credential = body.get("credential") if isinstance(body, dict) else None
    try:
        credential_type = CredentialType(body["type"]) if isinstance(credential, str) else None
    except (KeyError, ValueError):
        credential_type = None
    if credential_type is None:
        return jsonify(error="Send 'type' (QR_CODE or LICENSE_PLATE) and 'credential'"), 400

    handle = cpms().gates.process_entry if direction == "entry" else cpms().gates.process_exit
    try:
        decision = handle(gate_id, credential, credential_type)
    except NotFoundError as error:
        return jsonify(error=str(error)), 404
    return jsonify(
        result=decision.result.value,
        message=decision.message,
        plate=decision.plate_number,
        session_id=decision.session_id,
        alternative_zone=decision.alternative_zone,
    )
