"""The acceptance test plan of Section 10, automated: one test per AT1-AT34."""
import csv
import io
import sqlite3
import time
from datetime import date, timedelta

import pytest

from cpms.errors import BusinessRuleError, ValidationError
from cpms.models import (
    AccessResult,
    CredentialType,
    FineStatus,
    GateDirection,
    ParkingSession,
    PassStatus,
    PaymentStatus,
    PermitStatus,
    PermitType,
    SessionStatus,
    ViolationType,
)
from cpms.services.external import SandboxPaymentGateway

APPROVED = SandboxPaymentGateway.APPROVED_CARD
DECLINED = SandboxPaymentGateway.DECLINED_CARD
QR = CredentialType.QR_CODE


# --- FR1: authentication and role-based access ---------------------------


def test_at01_login_shows_only_the_functions_of_the_role(browser):
    started = time.perf_counter()
    page = browser.login("student").text
    assert time.perf_counter() - started < 3
    assert "My parking" in page
    assert "/admin/" not in page


def test_at02_wrong_password_is_rejected_and_logged(browser, campus):
    response = browser.login("student", password="wrong")
    assert response.status_code == 401
    assert "Wrong e-mail or password." in response.text
    with browser.client.session_transaction() as session:
        assert "user_id" not in session
    assert campus.audit_actions() == ["LOGIN_FAILED"]


def test_at03_student_cannot_open_an_admin_page(browser):
    browser.login("student")
    response = browser.get("/admin/zones")
    assert response.status_code == 403
    assert "Fine schedule" not in response.text


# --- FR2: vehicle registration -------------------------------------------


def test_at04_register_a_valid_vehicle(campus):
    vehicle = campus.register("ABC 1234")
    stored = campus.cpms.registration.list_vehicles(campus.student)
    assert [v.vehicle_id for v in stored] == [vehicle.vehicle_id]
    assert stored[0].is_active


def test_at05_third_vehicle_is_refused(campus):
    campus.register("ABC 1")
    campus.register("ABC 2")
    with pytest.raises(BusinessRuleError, match="Vehicle limit reached"):
        campus.register("ABC 3")
    assert len(campus.cpms.registration.list_vehicles(campus.student)) == 2


def test_at06_duplicate_and_invalid_plates_are_refused(campus):
    campus.register("ABC 1234", campus.other_student)
    with pytest.raises(BusinessRuleError, match="already registered"):
        campus.register("abc-1234")
    with pytest.raises(ValidationError, match="Invalid plate"):
        campus.register("12#")
    assert campus.cpms.registration.list_vehicles(campus.student) == []


# --- FR3: permit application ---------------------------------------------


def test_at07_eligible_student_application_is_pending(campus):
    permit = campus.permit(campus.apply())
    assert permit.status is PermitStatus.PENDING
    assert permit.type is PermitType.STUDENT_SEMESTER
    assert permit.permit_id


def test_at08_overdue_fine_blocks_the_application(campus):
    vehicle = campus.register("ABC 1234")
    campus.fine()
    campus.clock.advance(days=15)
    campus.cpms.maintenance.run_daily_job()
    with pytest.raises(BusinessRuleError, match="overdue fine"):
        campus.cpms.registration.apply_for_permit(campus.student, vehicle.vehicle_id)
    assert campus.cpms.permits.find_by_member(campus.student) == []


def test_at09_inactive_member_cannot_apply(campus):
    vehicle = campus.register("ABC 1234")
    campus.directory.inactive.add("ID-student")
    with pytest.raises(BusinessRuleError, match="not active in SIS/HR"):
        campus.cpms.registration.apply_for_permit(campus.student, vehicle.vehicle_id)


# --- FR4: review and digital permit --------------------------------------


def test_at10_approval_activates_the_permit(campus):
    permit = campus.permit(campus.issue_permit())
    other = campus.issue_permit("XYZ 1", campus.other_student)
    assert permit.status is PermitStatus.ACTIVE
    assert permit.expiry_date == date(2027, 1, 31)  # end of the fall semester
    assert permit.qr_code and permit.qr_code != other.qr_code
    assert any("approved" in message for message in campus.inbox(campus.student))
    assert "PERMIT_ACTIVE" in campus.audit_actions()


def test_at11_rejection_needs_a_reason(campus):
    permit = campus.apply()
    review = campus.cpms.registration.review_application
    with pytest.raises(ValidationError, match="reason is required"):
        review(permit.permit_id, campus.admin, False, "  ")
    assert campus.permit(permit).status is PermitStatus.PENDING

    review(permit.permit_id, campus.admin, False, "Documents missing")
    assert campus.permit(permit).status is PermitStatus.REJECTED
    assert campus.permit(permit).decision_reason == "Documents missing"
    assert any("Documents missing" in message for message in campus.inbox(campus.student))


# --- FR5: permit lifecycle -----------------------------------------------


def test_at12_reminder_before_and_expiry_after_the_last_day(campus):
    permit = campus.issue_permit()
    campus.clock.current = campus.clock.current.replace(year=2027, month=1, day=24)
    campus.cpms.maintenance.run_daily_job()
    assert any("expires on 31 Jan 2027" in message for message in campus.inbox(campus.student))
    assert campus.permit(permit).status is PermitStatus.ACTIVE

    campus.clock.advance(days=8)
    campus.cpms.maintenance.run_daily_job()
    assert campus.permit(permit).status is PermitStatus.EXPIRED
    assert campus.enter("A", "ABC 1234").result is AccessResult.DENIED


def test_at13_revoked_permit_is_denied_at_the_gate(campus):
    permit = campus.issue_permit()
    campus.cpms.registration.revoke_permit(permit.permit_id, campus.admin, "misuse")
    assert campus.permit(permit).status is PermitStatus.REVOKED
    assert campus.permit(permit).decision_reason == "misuse"
    assert "PERMIT_REVOKED" in campus.audit_actions()
    assert campus.enter("A", permit.qr_code, QR).result is AccessResult.DENIED


def test_at14_overdue_fine_suspends_and_payment_reactivates(campus):
    permit = campus.issue_permit()
    fine = campus.fine()
    campus.clock.advance(days=15)
    campus.cpms.maintenance.run_daily_job()
    assert campus.stored_fine(fine).status is FineStatus.OVERDUE
    assert campus.permit(permit).status is PermitStatus.SUSPENDED

    campus.cpms.enforcement.pay_fine(fine.fine_id, campus.student, APPROVED)
    assert campus.permit(permit).status is PermitStatus.ACTIVE


# --- FR6: gate entry -----------------------------------------------------


def test_at15_valid_permit_enters_within_two_seconds(campus):
    permit = campus.issue_permit()
    campus.set_occupancy("A", 50)
    started = time.perf_counter()
    decision = campus.enter("A", permit.qr_code, QR)
    assert time.perf_counter() - started < 2
    assert decision.result is AccessResult.GRANTED
    session = campus.cpms.sessions.find_by_id(decision.session_id)
    assert session.status is SessionStatus.ACTIVE
    assert campus.zone("A").occupied_count == 51
    gate = campus.cpms.gate_repository.find_by_id(campus.gates["A", GateDirection.ENTRY])
    assert gate.is_barrier_open


def test_at16_expired_permit_is_denied(campus):
    permit = campus.issue_permit()
    campus.clock.advance(days=200)
    decision = campus.enter("A", permit.qr_code, QR)
    assert decision.result is AccessResult.DENIED
    assert "expired" in decision.message
    assert campus.cpms.sessions.find_open() == []
    assert campus.zone("A").occupied_count == 0


def test_at17_permit_type_not_allowed_lists_the_right_zones(campus):
    permit = campus.issue_permit()
    decision = campus.enter("C", permit.qr_code, QR)
    assert decision.result is AccessResult.DENIED
    assert "Zone A, Zone B" in decision.message
    assert campus.cpms.sessions.find_open() == []


# --- FR7: gate exit ------------------------------------------------------


def test_at18_exit_closes_the_session(campus):
    campus.issue_permit()
    campus.set_occupancy("A", 50)
    session_id = campus.enter("A", "ABC 1234").session_id
    campus.clock.advance(hours=2)
    assert campus.leave("A", "ABC 1234").result is AccessResult.GRANTED
    session = campus.cpms.sessions.find_by_id(session_id)
    assert session.status is SessionStatus.CLOSED
    assert session.exit_time == campus.clock.now()
    assert campus.zone("A").occupied_count == 50


def test_at19_exit_without_a_session_is_denied(campus):
    campus.set_occupancy("A", 5)
    decision = campus.leave("A", "ABC 1234")
    assert decision.result is AccessResult.DENIED
    assert "contact security" in decision.message
    assert campus.zone("A").occupied_count == 5


# --- FR8: availability and redirection -----------------------------------


def test_at20_availability_follows_an_entry(browser, campus):
    campus.issue_permit()
    campus.set_occupancy("A", 60)
    browser.login("student")
    zone_id = campus.zone_ids["A"]
    assert browser.get("/availability.json").json[zone_id]["free"] == 40
    campus.enter("A", "ABC 1234")
    assert browser.get("/availability.json").json[zone_id]["free"] == 39


def test_at21_full_zone_redirects_to_a_free_one(campus):
    campus.issue_permit()
    campus.set_occupancy("A", 100)
    decision = campus.enter("A", "ABC 1234")
    assert decision.result is AccessResult.REDIRECTED
    assert "Zone B - 10 free" in decision.message
    assert campus.cpms.sessions.find_open() == []


# --- FR9: visitor passes -------------------------------------------------


def invite(campus, plate: str, days_ahead: int = 1):
    visit_date = campus.clock.today() + timedelta(days=days_ahead)
    return campus.cpms.visitors.register_visitor(
        campus.student, "Omar Ali", "01012345678", plate, visit_date
    )


def test_at22_visitor_pass_is_sent_and_used(campus):
    visitor_pass = invite(campus, "VIS 1")
    assert visitor_pass.status is PassStatus.ISSUED
    recipient, message = campus.messages.sent[-1]
    assert recipient == "01012345678"
    assert visitor_pass.qr_code in message

    campus.clock.advance(days=1)
    assert campus.enter("V", visitor_pass.qr_code, QR).result is AccessResult.GRANTED
    assert campus.cpms.passes.find_by_id(visitor_pass.pass_id).status is PassStatus.ENTERED


def test_at23_fourth_visitor_of_the_day_is_refused(campus):
    for number in range(1, 4):
        invite(campus, f"VIS {number}")
    with pytest.raises(BusinessRuleError, match="Daily visitor limit reached"):
        invite(campus, "VIS 4")


def test_at24_pass_on_the_wrong_date_or_twice_is_denied(campus):
    late = invite(campus, "VIS 1", days_ahead=0)
    used = invite(campus, "VIS 2", days_ahead=0)
    campus.enter("V", used.qr_code, QR)
    campus.leave("V", used.qr_code, QR)
    assert campus.cpms.passes.find_by_id(used.pass_id).status is PassStatus.COMPLETED
    assert campus.enter("V", used.qr_code, QR).result is AccessResult.DENIED

    campus.clock.advance(days=1)
    assert campus.enter("V", late.qr_code, QR).result is AccessResult.DENIED


# --- FR10: violations ----------------------------------------------------


def test_at25_violation_fines_the_owner(campus):
    campus.register("ABC 1234")
    fine = campus.fine()
    assert fine.amount == 200
    assert fine.status is FineStatus.UNPAID
    assert fine.due_date == campus.clock.today() + timedelta(days=14)
    violation = campus.cpms.violations.find_by_id(fine.violation_id)
    assert violation.recorded_at == campus.clock.now()
    assert any("Fine of 200.00 EGP" in message for message in campus.inbox(campus.student))


def test_at26_unknown_plate_is_flagged_without_a_fine(campus):
    violation = campus.cpms.enforcement.record_violation(
        campus.officer, "ZZZ 999", ViolationType.NO_VALID_PERMIT, "Zone A"
    )
    stored = campus.cpms.violations.find_by_id(violation.violation_id)
    assert stored.needs_follow_up
    assert campus.cpms.fines.find_by_violation(violation.violation_id) is None


# --- FR11: payment -------------------------------------------------------


def test_at27_successful_payment(campus):
    campus.register("ABC 1234")
    fine = campus.fine()
    payment = campus.cpms.enforcement.pay_fine(fine.fine_id, campus.student, APPROVED)
    assert payment.status is PaymentStatus.SUCCESS
    assert payment.transaction_ref.startswith("TXN-")
    assert campus.stored_fine(fine).status is FineStatus.PAID
    assert any(message.startswith("Receipt") for message in campus.inbox(campus.student))

    columns = {row["name"] for row in campus.cpms.database.execute("PRAGMA table_info(payments)")}
    assert not any("card" in column for column in columns)
    stored = campus.cpms.database.execute("SELECT * FROM payments")
    assert all(APPROVED not in map(str, row) for row in stored)


def test_at28_declined_payment_keeps_the_fine_unpaid(campus):
    campus.register("ABC 1234")
    fine = campus.fine()
    payment = campus.cpms.enforcement.pay_fine(fine.fine_id, campus.student, DECLINED)
    assert payment.status is PaymentStatus.FAILED
    assert campus.stored_fine(fine).status is FineStatus.UNPAID
    assert any("failed" in message for message in campus.inbox(campus.student))


# --- FR12: appeals -------------------------------------------------------


def test_at29_appeal_accepted_and_late_appeal_refused(campus):
    campus.register("ABC 1234")
    late = campus.fine()
    campus.clock.advance(days=5)
    recent = campus.fine()
    campus.clock.advance(days=3)
    enforcement = campus.cpms.enforcement

    enforcement.submit_appeal(recent.fine_id, campus.student, "The sign was hidden")
    assert campus.stored_fine(recent).status is FineStatus.UNDER_APPEAL
    enforcement.decide_appeal(recent.fine_id, campus.admin, accepted=True)
    assert campus.stored_fine(recent).status is FineStatus.WAIVED
    assert any("accepted" in message for message in campus.inbox(campus.student))

    with pytest.raises(BusinessRuleError, match="window has closed"):
        enforcement.submit_appeal(late.fine_id, campus.student, "Too late")


def test_at30_rejected_appeal_extends_the_due_date(campus):
    campus.register("ABC 1234")
    fine = campus.fine()
    enforcement = campus.cpms.enforcement
    enforcement.submit_appeal(fine.fine_id, campus.student, "I disagree")
    campus.clock.advance(days=13)  # the fine is due tomorrow
    enforcement.decide_appeal(fine.fine_id, campus.admin, accepted=False)
    stored = campus.stored_fine(fine)
    assert stored.status is FineStatus.UNPAID
    assert stored.due_date == campus.clock.today() + timedelta(days=7)
    assert any("rejected" in message for message in campus.inbox(campus.student))


# --- FR13: override and audit log ----------------------------------------


def test_at31_manual_override_needs_a_reason_and_is_logged(campus):
    gate = campus.gates["A", GateDirection.ENTRY]
    gates = campus.cpms.gates
    gates.set_manual_mode(gate, campus.officer, enabled=True)
    with pytest.raises(ValidationError, match="reason is required"):
        gates.manual_override(gate, campus.officer, "ABC 1234", "")
    assert campus.cpms.sessions.find_open() == []

    session = gates.manual_override(gate, campus.officer, "ABC 1234", "Scanner broken")
    assert campus.cpms.sessions.find_by_id(session.session_id).is_manual_override
    entry = campus.cpms.audit.get_entries()[0]
    assert entry.action == "MANUAL_OVERRIDE"
    assert entry.performed_by == "officer@uni.example"
    assert "ABC 1234" in entry.details and "Scanner broken" in entry.details


def test_at32_audit_log_cannot_be_changed(campus, browser):
    campus.issue_permit()
    for statement in ("UPDATE audit_log SET details = 'x'", "DELETE FROM audit_log"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            campus.cpms.database.execute(statement)
    browser.login("student")
    assert browser.get("/admin/audit-log").status_code == 403


# --- FR14: administration and reports ------------------------------------


def test_at33_capacity_below_occupancy_redirects_new_entries(campus):
    campus.issue_permit()
    campus.set_occupancy("A", 85)
    campus.cpms.administration.update_zone(
        campus.admin,
        campus.zone_ids["A"],
        "Zone A",
        80,
        {PermitType.STUDENT_SEMESTER},
        False,
        (0, 0),
        is_confirmed=True,
    )
    assert campus.zone("A").get_available_spaces() == 0
    assert campus.enter("A", "ABC 1234").result is AccessResult.REDIRECTED
    assert "ZONE_UPDATED" in campus.audit_actions()


def test_at34_reports_match_the_seeded_data(campus, browser):
    start = campus.clock.now()
    for number in range(120):
        entry = start + timedelta(days=number % 7, minutes=number)
        session = ParkingSession(
            f"CAR {number}",
            campus.zone_ids["A" if number < 70 else "B"],
            campus.gates["A" if number < 70 else "B", GateDirection.ENTRY],
            entry,
            entry + timedelta(hours=8),
        )
        session.close(entry + timedelta(hours=1))
        campus.cpms.sessions.save(session)
    campus.register("ABC 1234")
    for _ in range(5):
        campus.fine()
        campus.clock.advance(days=1)

    browser.login("admin")
    period = f"start={start.date()}&end={start.date() + timedelta(days=6)}"

    def download(name: str) -> list[list[str]]:
        response = browser.get(f"/admin/reports?name={name}&{period}&format=csv")
        assert response.mimetype == "text/csv"
        return list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))

    occupancy = {row[0]: row for row in download("occupancy")}
    assert occupancy["Zone A"][1:3] == ["70", "70"]
    assert occupancy["Zone B"][1:3] == ["50", "50"]
    assert occupancy["Total"][1:3] == ["120", "120"]
    violations = {row[0]: row for row in download("violations")}
    assert violations["Total"][1:4] == ["5", "5", "1000.0"]

    page = browser.get(f"/admin/reports?name=occupancy&{period}").text
    assert '<td class="number">120</td>' in page
