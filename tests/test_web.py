"""Tests of the view layer: pages, forms, security and the gate API."""
import io

import pytest
from conftest import GATE_KEY, Browser

from cpms.app import create_app
from cpms.models import GateDirection, PermitStatus, PermitType, ViolationType

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32

PAGES = {
    "student": ["/dashboard", "/vehicles/new", "/visitors", "/fines"],
    "officer": ["/security/gates", "/security/violations", "/security/walk-ins"],
    "admin": [
        "/admin/permits", "/admin/appeals", "/admin/zones", "/admin/zones/new", "/admin/reports",
        "/admin/reports?name=permits", "/admin/reports?name=violations", "/admin/audit-log",
        "/admin/outbox", "/security/violations",
    ],
}
SHARED_PAGES = ["/availability", "/notifications", "/profile"]


@pytest.mark.parametrize("role", PAGES)
def test_every_page_opens_for_its_role(browser, campus, role):
    campus.issue_permit()
    campus.enter("A", "ABC 1234")
    campus.fine()
    browser.login(role)
    for url in PAGES[role] + SHARED_PAGES:
        assert browser.get(url).status_code == 200, url


@pytest.mark.parametrize("role", PAGES)
def test_pages_of_other_roles_are_forbidden(browser, role):
    browser.login(role)
    for other, urls in PAGES.items():
        for url in set(urls) - set(PAGES[role]) if other != role else []:
            assert browser.get(url).status_code == 403, url


def test_pages_require_a_login(browser):
    for url in [*SHARED_PAGES, *PAGES["student"], *PAGES["admin"]]:
        response = browser.get(url)
        assert response.status_code == 302 and response.location == "/login", url


def test_forms_without_a_csrf_token_are_refused(browser, campus):
    browser.login("student")
    form = {"plate": "ABC 1234", "make": "A", "model": "B", "color": "C"}
    assert browser.client.post("/vehicles/new", data=form).status_code == 400
    assert campus.cpms.registration.list_vehicles(campus.student) == []


def test_member_journey_from_vehicle_to_qr_code(browser, campus):
    browser.login("student")
    form = {"plate": "abc1234", "make": "Hyundai", "model": "Elantra", "color": "White"}
    assert "ABC 1234 registered" in browser.post("/vehicles/new", form).text
    vehicle = campus.cpms.registration.list_vehicles(campus.student)[0]
    assert "submitted" in browser.post(f"/vehicles/{vehicle.vehicle_id}/permit").text
    permit = campus.cpms.permits.find_by_status(PermitStatus.PENDING)[0]

    browser.post("/logout")
    browser.login("admin")
    page = browser.post(f"/admin/permits/{permit.permit_id}/approve")
    assert "Decision saved" in page.text

    browser.post("/logout")
    browser.login("student")
    page = browser.get(f"/permits/{permit.permit_id}").text
    assert "data:image/svg+xml" in page
    assert campus.permit(permit).qr_code in page


def test_form_keeps_its_values_after_an_error(browser):
    browser.login("student")
    page = browser.post(
        "/vehicles/new", {"plate": "12#", "make": "Hyundai", "model": "X", "color": "Red"}
    ).text
    assert "Invalid plate number" in page
    assert 'value="Hyundai"' in page


def test_user_input_is_escaped(browser, campus):
    browser.login("student")
    browser.post(
        "/vehicles/new",
        {"plate": "ABC 1", "make": "<script>alert(1)</script>", "model": "X", "color": "Red"},
    )
    page = browser.get("/dashboard").text
    assert "<script>alert(1)" not in page
    assert "&lt;script&gt;" in page


def test_visitor_opens_the_pass_without_an_account(app, browser, campus):
    visitor_pass = campus.cpms.visitors.register_visitor(
        campus.student, "Omar Ali", "01012345678", "VIS 1", campus.clock.today()
    )
    response = browser.get(f"/pass/{visitor_pass.qr_code}")
    assert "Omar Ali" in response.text
    assert browser.get("/pass/guess").status_code == 404


def test_officer_scans_and_overrides_at_the_gate_console(browser, campus):
    campus.issue_permit()
    gate = campus.gates["A", GateDirection.ENTRY]
    browser.login("officer")
    scan = {"direction": "ENTRY", "credential_type": "LICENSE_PLATE", "credential": "ABC 1234"}
    assert "Granted: Welcome to Zone A" in browser.post(f"/security/gates/{gate}/scan", scan).text

    browser.post(f"/security/gates/{gate}/mode", {"mode": "manual"})
    page = browser.post(f"/security/gates/{gate}/override", {"plate": "XYZ 1", "reason": ""}).text
    assert "reason is required" in page
    page = browser.post(
        f"/security/gates/{gate}/override", {"plate": "XYZ 1", "reason": "Scanner broken"}
    ).text
    assert "written to the audit log" in page
    assert campus.zone("A").occupied_count == 2


def test_evidence_photo_is_private(browser, campus):
    campus.register("ABC 1234")
    browser.login("officer")
    form = {"plate": "ABC 1234", "type": "WRONG_ZONE", "location": "Zone C"}
    page = browser.post(
        "/security/violations",
        {**form, "photo": (io.BytesIO(b"<script>"), "photo.png")},
        content_type="multipart/form-data",
    )
    assert "must be a JPEG or PNG" in page.text
    browser.post(
        "/security/violations",
        {**form, "photo": (io.BytesIO(PNG), "photo.png")},
        content_type="multipart/form-data",
    )
    violation = campus.cpms.violations.find_recent(1)[0]
    url = f"/violations/{violation.violation_id}/photo"
    for name, status in [("officer", 200), ("student", 200), ("other", 403)]:
        browser.post("/logout")
        browser.login(name)
        assert browser.get(url).status_code == status, name


def test_unconfirmed_duplicate_leaves_no_photo_behind(browser, campus, tmp_path):
    campus.register("ABC 1234")
    campus.fine()
    browser.login("officer")
    page = browser.post(
        "/security/violations",
        {
            "plate": "ABC 1234", "type": "WRONG_ZONE", "location": "Zone C",
            "photo": (io.BytesIO(PNG), "photo.png"),
        },
        content_type="multipart/form-data",
    )
    assert "Save it anyway" in page.text
    assert list(tmp_path.glob("*.png")) == []


def test_fine_pages_pay_and_appeal(browser, campus):
    campus.register("ABC 1234")
    first, second = campus.fine(), campus.fine(kind=ViolationType.DOUBLE_PARKING)
    browser.login("student")
    page = browser.post(f"/fines/{first.fine_id}/pay", {"card_token": "tok_test_declined"}).text
    assert "Payment failed" in page
    page = browser.post(f"/fines/{first.fine_id}/pay", {"card_token": "tok_test_approved"}).text
    assert "Receipt" in page
    page = browser.post(f"/fines/{second.fine_id}/appeal", {"reason": "Wrong car"}).text
    assert "Appeal submitted" in page

    browser.post("/logout")
    browser.login("admin")
    assert "Wrong car" in browser.get("/admin/appeals").text
    page = browser.post(f"/admin/appeals/{second.fine_id}", {"decision": "accept"}).text
    assert "waived" in page


def test_zone_form_asks_before_reducing_capacity(browser, campus):
    campus.set_occupancy("A", 85)
    browser.login("admin")
    url = f"/admin/zones/{campus.zone_ids['A']}"
    form = {
        "name": "Zone A", "capacity": "80", "permit_types": PermitType.STUDENT_SEMESTER.value,
        "position_x": "0", "position_y": "0",
    }
    assert "85 vehicles" in browser.post(url, form).text
    assert campus.zone("A").capacity == 100
    assert "Zone saved" in browser.post(url, {**form, "confirm": "on"}).text
    assert campus.zone("A").capacity == 80


@pytest.mark.parametrize(
    "query", ["start=bad", "start=2026-10-05&end=2026-10-01", "name=unknown"]
)
def test_bad_report_requests_show_a_message(browser, query):
    browser.login("admin")
    response = browser.get(f"/admin/reports?{query}")
    assert response.status_code == 200
    assert "notice-error" in response.text


def test_responses_carry_security_headers(browser):
    headers = browser.get("/login").headers
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"


# --- gate API ------------------------------------------------------------


def call_gate(app, gate_id: str, action: str, body, key: str = GATE_KEY):
    return app.test_client().post(
        f"/api/gates/{gate_id}/{action}", json=body, headers={"X-Gate-Key": key}
    )


def test_gate_api_handles_entry_and_exit(app, campus):
    permit = campus.issue_permit()
    entry, exit_ = (campus.gates["A", direction] for direction in GateDirection)
    response = call_gate(app, entry, "entry", {"type": "QR_CODE", "credential": permit.qr_code})
    assert response.json["result"] == "GRANTED"
    response = call_gate(app, exit_, "exit", {"type": "LICENSE_PLATE", "credential": "ABC 1234"})
    assert response.json["result"] == "GRANTED"


def test_gate_api_refuses_bad_requests(app, campus):
    gate = campus.gates["A", GateDirection.ENTRY]
    good = {"type": "QR_CODE", "credential": "x"}
    assert call_gate(app, gate, "entry", good, key="wrong").status_code == 401
    assert call_gate(app, "GAT-NONE", "entry", good).status_code == 404
    for body in [None, [], {}, {"type": "QR_CODE"}, {"type": "X", "credential": "x"}]:
        assert call_gate(app, gate, "entry", body).status_code == 400, body


# --- demo mode -----------------------------------------------------------


def test_demo_clock_moves_the_whole_system():
    app = create_app(
        {"DATABASE": ":memory:", "SECRET_KEY": "x", "GATE_API_KEY": "y", "DEMO_MODE": True}
    )
    browser = Browser(app)
    browser.post("/login", {"email": "admin@campus.example", "password": "parking2026"})
    page = browser.post("/admin/demo-clock", {"days": "15"}).text
    assert "fines overdue 1" in page
    assert "between 1 and 400" in browser.post("/admin/demo-clock", {"days": "-1"}).text
    app.extensions["cpms"].database.close()


def test_demo_clock_is_hidden_outside_demo_mode(browser):
    browser.login("admin")
    assert browser.get("/admin/demo-clock").status_code == 404


# --- remaining form actions ----------------------------------------------


def test_contact_details_are_validated_and_used(browser, campus):
    browser.login("student")
    assert "valid e-mail" in browser.post("/profile", {"contact_email": "bad", "phone": ""}).text
    form = {"contact_email": "me@mail.example", "phone": "01011112222"}
    assert "Contact details saved" in browser.post("/profile", form).text
    campus.register("ABC 1234")
    campus.fine()
    assert campus.messages.sent[-1][0] == "me@mail.example"


def test_host_creates_and_cancels_a_pass(browser, campus):
    browser.login("student")
    form = {"name": "Omar", "phone": "123", "plate": "VIS 1", "visit_date": "2026-10-05"}
    assert "valid mobile number" in browser.post("/visitors", form).text
    assert "not a valid date" in browser.post("/visitors", {**form, "visit_date": ""}).text
    assert "Pass created" in browser.post("/visitors", {**form, "phone": "01012345678"}).text
    visitor_pass = campus.cpms.visitors.list_passes(campus.student)[0]
    page = browser.post(f"/visitors/{visitor_pass.pass_id}/cancel").text
    assert "Visitor pass cancelled" in page


def test_officer_registers_a_walk_in_and_closes_a_session(browser, campus):
    browser.login("officer")
    form = {"host_id": "ID-staff", "name": "Omar", "phone": "01012345678", "plate": "VIS 1"}
    assert "Visitor registered" in browser.post("/security/walk-ins", form).text
    campus.enter("V", "VIS 1")
    session = campus.cpms.sessions.find_open()[0]
    page = browser.post(f"/security/sessions/{session.session_id}/close").text
    assert "Parking session closed" in page
    assert campus.zone("V").occupied_count == 0


def test_admin_creates_a_zone_and_changes_fines(browser, campus):
    browser.login("admin")
    form = {"name": "Zone E", "capacity": "ten", "position_x": "0", "position_y": "0"}
    assert "Capacity must be a number" in browser.post("/admin/zones/new", form).text
    form |= {"capacity": "10", "is_visitor_zone": "on"}
    assert "Zone E created" in browser.post("/admin/zones/new", form).text
    amounts = {violation_type.value: "350" for violation_type in ViolationType}
    assert "Fine schedule saved" in browser.post("/admin/fine-schedule", amounts).text
    assert campus.cpms.schedule.get_amount(ViolationType.OVERSTAY) == 350
