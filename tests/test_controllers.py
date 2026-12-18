"""Controller tests for rules and failures that the acceptance plan does not cover."""
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from cpms.container import Container
from cpms.errors import (
    AuthorizationError,
    BusinessRuleError,
    ConfirmationRequiredError,
    ExternalServiceError,
    NotFoundError,
    ValidationError,
)
from cpms.models import (
    AccessResult,
    CredentialType,
    FineStatus,
    GateDirection,
    PassStatus,
    PermitStatus,
    PermitType,
    SessionStatus,
    ViolationType,
)
from cpms.seed import seed_demo_data
from cpms.services.external import (
    JsonUniversityDirectory,
    SandboxPaymentGateway,
    hash_password,
    verify_password,
)

ENTRY, EXIT = GateDirection.ENTRY, GateDirection.EXIT
APPROVED = SandboxPaymentGateway.APPROVED_CARD


# --- registration --------------------------------------------------------


def test_vehicle_is_not_saved_while_sis_is_down(campus):
    campus.directory.is_down = True
    with pytest.raises(ExternalServiceError, match="Try again later"):
        campus.register("ABC 1234")
    assert campus.cpms.registration.list_vehicles(campus.student) == []


def test_vehicle_can_have_only_one_open_permit(campus):
    permit = campus.apply()
    with pytest.raises(BusinessRuleError, match="already has a permit"):
        campus.cpms.registration.apply_for_permit(campus.student, permit.vehicle_id)


def test_rejected_member_can_apply_again_and_enter(campus):
    first = campus.apply()
    registration = campus.cpms.registration
    registration.review_application(first.permit_id, campus.admin, False, "Wrong colour")
    second = registration.apply_for_permit(campus.student, first.vehicle_id)
    registration.review_application(second.permit_id, campus.admin, True)
    assert campus.enter("A", "ABC 1234").result is AccessResult.GRANTED


def test_removing_a_vehicle_revokes_its_permit_and_frees_the_plate(campus):
    permit = campus.issue_permit()
    campus.cpms.registration.remove_vehicle(campus.student, permit.vehicle_id)
    assert campus.permit(permit).status is PermitStatus.REVOKED
    assert campus.register("ABC 1234", campus.other_student).is_active


def test_parked_vehicle_cannot_be_removed(campus):
    permit = campus.issue_permit()
    campus.enter("A", "ABC 1234")
    with pytest.raises(BusinessRuleError, match="still parked"):
        campus.cpms.registration.remove_vehicle(campus.student, permit.vehicle_id)


def test_members_cannot_use_each_others_records(campus):
    permit = campus.issue_permit()
    fine = campus.fine()
    with pytest.raises(NotFoundError):
        campus.cpms.registration.get_member_permit(campus.other_student, permit.permit_id)
    with pytest.raises(NotFoundError):
        campus.cpms.registration.apply_for_permit(campus.other_student, permit.vehicle_id)
    with pytest.raises(NotFoundError):
        campus.cpms.enforcement.pay_fine(fine.fine_id, campus.other_student, APPROVED)


def test_controllers_enforce_roles_themselves(campus):
    permit = campus.apply()
    with pytest.raises(AuthorizationError):
        campus.cpms.registration.review_application(permit.permit_id, campus.student, True)
    with pytest.raises(AuthorizationError):
        campus.cpms.gates.set_manual_mode(campus.gates["A", ENTRY], campus.admin, True)
    with pytest.raises(AuthorizationError):
        campus.cpms.administration.get_audit_log(campus.officer)


def test_late_applications_are_highlighted(campus):
    campus.apply()
    campus.clock.advance(days=2)
    assert not campus.cpms.registration.list_pending(campus.admin)[0].is_late
    campus.clock.advance(days=1)
    assert campus.cpms.registration.list_pending(campus.admin)[0].is_late


def test_expiry_reminder_is_sent_once(campus):
    campus.issue_permit()
    campus.clock.advance(days=113)
    assert campus.cpms.maintenance.run_daily_job()["expiry reminders"] == 1
    assert campus.cpms.maintenance.run_daily_job()["expiry reminders"] == 0


def test_payment_does_not_lift_an_administrators_suspension(campus):
    permit = campus.issue_permit()
    fine = campus.fine()
    campus.cpms.registration.suspend_permit(permit.permit_id, campus.admin, "Investigation")
    campus.clock.advance(days=15)
    campus.cpms.maintenance.run_daily_job()
    campus.cpms.enforcement.pay_fine(fine.fine_id, campus.student, APPROVED)
    assert campus.permit(permit).status is PermitStatus.SUSPENDED
    campus.cpms.registration.reactivate_permit(permit.permit_id, campus.admin)
    assert campus.permit(permit).status is PermitStatus.ACTIVE


def test_permit_stays_suspended_until_all_overdue_fines_are_paid(campus):
    permit = campus.issue_permit()
    fines = [campus.fine(), campus.fine(kind=ViolationType.DOUBLE_PARKING)]
    campus.clock.advance(days=15)
    campus.cpms.maintenance.run_daily_job()
    campus.cpms.enforcement.pay_fine(fines[0].fine_id, campus.student, APPROVED)
    assert campus.permit(permit).status is PermitStatus.SUSPENDED
    with pytest.raises(BusinessRuleError, match="overdue fine"):
        campus.cpms.registration.reactivate_permit(permit.permit_id, campus.admin)
    campus.cpms.enforcement.pay_fine(fines[1].fine_id, campus.student, APPROVED)
    assert campus.permit(permit).status is PermitStatus.ACTIVE


# --- gates ---------------------------------------------------------------


def test_vehicle_cannot_enter_twice(campus):
    campus.issue_permit()
    campus.enter("A", "ABC 1234")
    decision = campus.enter("B", "ABC 1234")
    assert decision.result is AccessResult.DENIED
    assert "already parked" in decision.message


def test_simultaneous_entries_never_overfill_a_zone(campus):
    """Ten cars arrive at once for the last three spaces."""
    for number in range(10):
        member = campus._add_user(f"driver{number}", campus.directory.records[0].role)
        campus.issue_permit(f"CAR {number}", member)
    campus.set_occupancy("A", 97)
    with ThreadPoolExecutor(max_workers=10) as pool:
        decisions = list(pool.map(lambda n: campus.enter("A", f"CAR {n}"), range(10)))
    results = [decision.result for decision in decisions]
    assert results.count(AccessResult.GRANTED) == 3
    assert results.count(AccessResult.REDIRECTED) == 7
    assert campus.zone("A").occupied_count == 100


def test_redirects_to_the_nearest_free_zone(campus):
    campus.add_zone("D", 5, {PermitType.STUDENT_SEMESTER}, position=(10, 0))
    campus.issue_permit()
    campus.set_occupancy("A", 100)
    assert campus.enter("A", "ABC 1234").alternative_zone == "Zone D"


def test_entry_is_denied_when_every_zone_is_full(campus):
    campus.issue_permit()
    campus.set_occupancy("A", 100)
    campus.set_occupancy("B", 10)
    decision = campus.enter("A", "ABC 1234")
    assert decision.result is AccessResult.DENIED
    assert "no other zone has space" in decision.message


def test_visitor_is_not_admitted_to_a_member_zone(campus):
    campus.cpms.visitors.register_visitor(
        campus.staff, "Omar", "01012345678", "VIS 1", campus.clock.today()
    )
    decision = campus.enter("A", "VIS 1")
    assert decision.result is AccessResult.DENIED
    assert "Zone V" in decision.message


@pytest.mark.parametrize("value", ["", "???", "ZZZ 999"])
def test_unknown_credentials_are_denied_and_logged(campus, value):
    assert campus.enter("A", value).result is AccessResult.DENIED
    assert campus.enter("A", value, CredentialType.QR_CODE).result is AccessResult.DENIED
    assert len(campus.cpms.gates.list_recent_events(campus.officer)) == 2


def test_offline_gate_denies_and_online_gate_refuses_override(campus):
    campus.issue_permit()
    gate = campus.gates["A", ENTRY]
    with pytest.raises(BusinessRuleError, match="gate is online"):
        campus.cpms.gates.manual_override(gate, campus.officer, "ABC 1234", "reason")
    campus.cpms.gates.set_manual_mode(gate, campus.officer, True)
    assert campus.enter("A", "ABC 1234").result is AccessResult.DENIED


def test_override_at_the_exit_closes_the_session(campus):
    campus.issue_permit()
    campus.enter("A", "ABC 1234")
    gate = campus.gates["A", EXIT]
    campus.cpms.gates.set_manual_mode(gate, campus.officer, True)
    campus.cpms.gates.manual_override(gate, campus.officer, "ABC 1234", "Scanner broken")
    assert campus.cpms.sessions.find_open() == []
    assert campus.zone("A").occupied_count == 0


def test_overstay_is_flagged_and_fined_at_the_exit(campus):
    campus.issue_permit()
    campus.enter("A", "ABC 1234")
    campus.clock.advance(hours=14, minutes=1)  # 23:01
    assert campus.cpms.gates.mark_overstays(campus.clock.now()) == 1
    assert campus.cpms.sessions.find_open()[0].status is SessionStatus.OVERSTAYED
    assert "ABC 1234 has overstayed." in campus.inbox(campus.officer)
    campus.leave("A", "ABC 1234")
    fine = campus.cpms.fines.find_by_member(campus.student)[0]
    violation = campus.cpms.violations.find_by_id(fine.violation_id)
    assert violation.type is ViolationType.OVERSTAY


def test_overstaying_visitor_is_charged_to_the_host(campus):
    campus.cpms.visitors.register_visitor(
        campus.staff, "Omar", "01012345678", "VIS 1", campus.clock.today()
    )
    campus.enter("V", "VIS 1")
    campus.clock.advance(days=1)
    assert campus.leave("V", "VIS 1").result is AccessResult.GRANTED
    assert campus.cpms.fines.find_by_member(campus.staff)[0].status is FineStatus.UNPAID


# --- visitors ------------------------------------------------------------


@pytest.mark.parametrize(("days", "is_allowed"), [(-1, False), (0, True), (30, True), (31, False)])
def test_visit_date_limits(campus, days, is_allowed):
    def register():
        return campus.cpms.visitors.register_visitor(
            campus.student,
            "Omar",
            "01012345678",
            "VIS 1",
            campus.clock.today() + timedelta(days=days),
        )

    if is_allowed:
        assert register().status is PassStatus.ISSUED
    else:
        with pytest.raises(ValidationError, match="visit date"):
            register()


def test_cancelled_pass_is_denied_and_does_not_count(campus):
    today = campus.clock.today()
    visitors = campus.cpms.visitors
    passes = [
        visitors.register_visitor(campus.student, "Omar", "01012345678", f"VIS {n}", today)
        for n in range(1, 4)
    ]
    visitors.cancel_pass(campus.student, passes[0].pass_id)
    decision = campus.enter("V", passes[0].qr_code, CredentialType.QR_CODE)
    assert decision.result is AccessResult.DENIED
    assert visitors.register_visitor(campus.student, "Ali", "01012345678", "VIS 4", today)


def test_walk_in_needs_a_known_host(campus):
    visitors = campus.cpms.visitors
    with pytest.raises(NotFoundError, match="university ID"):
        visitors.register_walk_in(campus.officer, "nobody", "Omar", "01012345678", "VIS 1")
    visitor_pass = visitors.register_walk_in(
        campus.officer, "ID-staff", "Omar", "01012345678", "VIS 1"
    )
    assert visitor_pass.host_id == campus.staff
    assert "WALK_IN_REGISTERED" in campus.audit_actions()


def test_unused_passes_expire(campus):
    visitor_pass = campus.cpms.visitors.register_visitor(
        campus.student, "Omar", "01012345678", "VIS 1", campus.clock.today()
    )
    campus.clock.advance(days=1)
    campus.cpms.maintenance.run_daily_job()
    assert campus.cpms.passes.find_by_id(visitor_pass.pass_id).status is PassStatus.EXPIRED


# --- enforcement ---------------------------------------------------------


def test_repeated_violation_needs_confirmation(campus):
    campus.register("ABC 1234")
    campus.fine()
    with pytest.raises(ConfirmationRequiredError):
        campus.fine()
    campus.cpms.enforcement.record_violation(
        campus.officer, "ABC 1234", ViolationType.WRONG_ZONE, "Zone C", is_duplicate_confirmed=True
    )
    assert len(campus.cpms.fines.find_by_member(campus.student)) == 2


def test_fine_cannot_be_paid_twice(campus):
    campus.register("ABC 1234")
    fine = campus.fine()
    campus.cpms.enforcement.pay_fine(fine.fine_id, campus.student, APPROVED)
    with pytest.raises(BusinessRuleError, match="cannot be paid"):
        campus.cpms.enforcement.pay_fine(fine.fine_id, campus.student, APPROVED)
    assert len(campus.cpms.payments.find_by_fine(fine.fine_id)) == 1


def test_schedule_change_does_not_affect_issued_fines(campus):
    campus.register("ABC 1234")
    fine = campus.fine()
    campus.cpms.administration.update_fine_schedule(campus.admin, {ViolationType.WRONG_ZONE: 500})
    campus.clock.advance(hours=2)
    assert campus.stored_fine(fine).amount == 200
    assert campus.fine().amount == 500


# --- administration ------------------------------------------------------


def test_capacity_below_occupancy_needs_confirmation(campus):
    campus.set_occupancy("A", 85)
    with pytest.raises(ConfirmationRequiredError, match="85 vehicles"):
        campus.cpms.administration.update_zone(
            campus.admin, campus.zone_ids["A"], "Zone A", 80, set(PermitType), False, (0, 0)
        )
    assert campus.zone("A").capacity == 100


def test_new_zone_gets_gates_and_a_unique_name(campus):
    create = campus.cpms.administration.create_zone
    zone = create(campus.admin, "Zone E", 5, set(PermitType), False, (0, 0))
    gates = [g for g in campus.cpms.gate_repository.find_all() if g.zone_id == zone.zone_id]
    assert {gate.direction for gate in gates} == {ENTRY, EXIT}
    with pytest.raises(BusinessRuleError, match="already exists"):
        create(campus.admin, "zone e", 5, set(PermitType), False, (0, 0))


@pytest.mark.parametrize("amount", [0, -1, float("nan"), float("inf")])
def test_invalid_fine_amounts_are_refused(campus, amount):
    with pytest.raises(ValidationError):
        campus.cpms.administration.update_fine_schedule(
            campus.admin, {ViolationType.WRONG_ZONE: amount}
        )


def test_tampering_with_the_database_file_is_detected(campus):
    campus.issue_permit()
    assert campus.cpms.audit.is_intact()
    campus.cpms.database.execute("DROP TRIGGER audit_log_no_update")
    campus.cpms.database.execute("UPDATE audit_log SET performed_by = 'x' WHERE sequence = 1")
    assert not campus.cpms.audit.is_intact()


# --- infrastructure ------------------------------------------------------


def test_failed_operation_leaves_no_partial_data(campus, monkeypatch):
    campus.register("ABC 1234")

    def fail(*args):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(campus.cpms.notifier, "notify_user", fail)
    with pytest.raises(sqlite3.OperationalError):
        campus.fine()
    assert campus.cpms.violations.find_recent(10) == []
    assert campus.cpms.fines.find_by_member(campus.student) == []


def test_undelivered_messages_are_retried(campus):
    campus.messages.is_down = True
    permit = campus.issue_permit()
    assert campus.permit(permit).status is PermitStatus.ACTIVE
    campus.messages.is_down = False
    assert campus.cpms.notifier.retry_failed() > 0
    assert any("approved" in message for _, message in campus.messages.sent)
    assert campus.cpms.notifier.retry_failed() == 0


def test_data_survives_a_restart(tmp_path):
    path = tmp_path / "cpms.sqlite3"
    first = Container(path)
    seed_demo_data(first)
    zones = [zone.zone_id for zone in first.zones.find_all()]
    first.database.close()
    second = Container(path)
    seed_demo_data(second)
    assert [zone.zone_id for zone in second.zones.find_all()] == zones
    assert second.audit.is_intact()
    second.database.close()


def test_passwords_are_salted_hashes():
    first, second = hash_password("secret"), hash_password("secret")
    assert first != second
    assert "secret" not in first
    assert verify_password("secret", first)
    assert not verify_password("Secret", first)


def test_directory_file_authenticates_the_demo_accounts():
    from cpms.container import DIRECTORY_FILE

    directory = JsonUniversityDirectory(DIRECTORY_FILE)
    assert directory.authenticate("student@campus.example", "parking2026").name == "Mona Adel"
    assert directory.authenticate("student@campus.example", "wrong") is None
    assert directory.authenticate("nobody@campus.example", "parking2026") is None
    assert not directory.verify_member("20190007")


def test_gate_decisions_meet_the_peak_load_target(campus):
    """NFR1: 200 gate events per minute, 95% of them answered within 2 seconds."""
    campus.issue_permit()
    durations = []
    for _ in range(100):
        for move in (campus.enter, campus.leave):
            started = time.perf_counter()
            assert move("A", "ABC 1234").result is AccessResult.GRANTED
            durations.append(time.perf_counter() - started)
    assert sum(durations) < 60
    assert sorted(durations)[int(len(durations) * 0.95)] < 2
