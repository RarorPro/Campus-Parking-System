"""Unit tests of the domain classes, without a database."""
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from cpms.errors import BusinessRuleError, InvalidTransitionError, ValidationError
from cpms.models import (
    AccessCredential,
    AuditLogEntry,
    Fine,
    FineStatus,
    ParkingAdministrator,
    ParkingPermit,
    ParkingSession,
    ParkingZone,
    Payment,
    Permission,
    PermitStatus,
    PermitType,
    SecurityOfficer,
    StaffMember,
    Student,
    SuspensionCause,
    UniversityMember,
    User,
    Visitor,
    VisitorPass,
    normalize_plate,
)
from cpms.models.common import semester_end, working_days_between

TODAY = date(2026, 10, 4)


def make_permit(status: PermitStatus = PermitStatus.PENDING) -> ParkingPermit:
    permit = ParkingPermit("VEH", "USR", "ABC 1", PermitType.STUDENT_SEMESTER, TODAY)
    if status is PermitStatus.REJECTED:
        permit.reject("reason")
    elif status is not PermitStatus.PENDING:
        permit.approve(TODAY, date(2027, 1, 31))
        if status is PermitStatus.SUSPENDED:
            permit.suspend("reason", SuspensionCause.ADMINISTRATOR)
        elif status is PermitStatus.REVOKED:
            permit.revoke("reason")
        elif status is PermitStatus.EXPIRED:
            permit.expire()
    return permit


def make_fine(**options) -> Fine:
    return Fine("VIO", "USR", 200, TODAY, TODAY + timedelta(days=14), **options)


# --- object-oriented structure -------------------------------------------


@pytest.mark.parametrize("abstract", [User, UniversityMember, AccessCredential])
def test_abstract_classes_cannot_be_created(abstract):
    with pytest.raises(TypeError, match="abstract"):
        abstract()


def test_members_answer_permit_questions_polymorphically():
    members = [Student("S", "s@u.example", "1"), StaffMember("T", "t@u.example", "2")]
    assert [m.get_eligible_permit_type() for m in members] == [
        PermitType.STUDENT_SEMESTER,
        PermitType.STAFF_ANNUAL,
    ]
    assert [m.calculate_permit_expiry(TODAY) for m in members] == [
        date(2027, 1, 31),
        date(2027, 10, 4),
    ]


def test_state_cannot_be_assigned_from_outside():
    with pytest.raises(AttributeError):
        make_permit().status = PermitStatus.ACTIVE
    with pytest.raises(AttributeError):
        make_fine().amount = 1


def test_roles_have_separate_permissions():
    student = Student("S", "s@u.example", "1")
    officer = SecurityOfficer("O", "o@u.example")
    admin = ParkingAdministrator("A", "a@u.example")
    assert [u.has_permission(Permission.OPERATE_GATES) for u in (student, officer, admin)] == [
        False,
        True,
        False,
    ]
    assert not officer.has_permission(Permission.VIEW_AUDIT_LOG)


# --- permit lifecycle (state diagram 14.1) -------------------------------

ALLOWED = {
    "approve": {PermitStatus.PENDING},
    "reject": {PermitStatus.PENDING},
    "suspend": {PermitStatus.ACTIVE},
    "reactivate": {PermitStatus.SUSPENDED},
    "revoke": {PermitStatus.ACTIVE, PermitStatus.SUSPENDED},
    "expire": {PermitStatus.ACTIVE, PermitStatus.SUSPENDED},
}
ARGUMENTS = {
    "approve": (TODAY, date(2027, 1, 31)),
    "reject": ("reason",),
    "suspend": ("reason", SuspensionCause.ADMINISTRATOR),
    "reactivate": (TODAY,),
    "revoke": ("reason",),
    "expire": (),
}


@pytest.mark.parametrize("status", PermitStatus)
@pytest.mark.parametrize("action", ALLOWED)
def test_permit_allows_exactly_the_transitions_of_the_diagram(action, status):
    permit = make_permit(status)
    perform = getattr(permit, action)
    if status in ALLOWED[action]:
        perform(*ARGUMENTS[action])
        assert permit.status is not status
    else:
        with pytest.raises(InvalidTransitionError):
            perform(*ARGUMENTS[action])
        assert permit.status is status


def test_permit_is_valid_from_its_first_to_its_last_day():
    permit = make_permit(PermitStatus.ACTIVE)
    assert permit.is_valid(TODAY)
    assert permit.is_valid(date(2027, 1, 31))
    assert not permit.is_valid(TODAY - timedelta(days=1))
    assert not permit.is_valid(date(2027, 2, 1))


def test_suspended_permit_cannot_be_reactivated_after_expiry():
    permit = make_permit(PermitStatus.SUSPENDED)
    with pytest.raises(InvalidTransitionError, match="expired"):
        permit.reactivate(date(2027, 2, 1))


# --- fine lifecycle (state diagram 14.3) ---------------------------------


def test_fine_is_overdue_only_after_the_due_date():
    fine = make_fine()
    assert not fine.is_overdue(fine.due_date)
    assert fine.is_overdue(fine.due_date + timedelta(days=1))


def test_fine_under_appeal_never_becomes_overdue():
    fine = make_fine()
    fine.submit_appeal("reason", TODAY)
    assert not fine.is_overdue(TODAY + timedelta(days=365))
    with pytest.raises(InvalidTransitionError):
        fine.mark_overdue()


@pytest.mark.parametrize(("days", "is_allowed"), [(0, True), (7, True), (8, False)])
def test_appeal_window_is_seven_days(days, is_allowed):
    assert make_fine().can_appeal(TODAY + timedelta(days=days)) is is_allowed


def test_fine_can_be_appealed_only_once():
    fine = make_fine()
    fine.submit_appeal("reason", TODAY)
    fine.resolve_appeal(False, TODAY)
    with pytest.raises(BusinessRuleError, match="already appealed"):
        fine.submit_appeal("again", TODAY)


def test_rejected_appeal_never_shortens_the_due_date():
    fine = make_fine()
    original = fine.due_date
    fine.submit_appeal("reason", TODAY)
    fine.resolve_appeal(False, TODAY)
    assert fine.due_date == original


def test_fine_is_paid_only_by_its_own_confirmed_payment():
    fine = make_fine()
    pending = Payment(fine.fine_id, fine.amount)
    foreign = Payment("FIN-OTHER", fine.amount)
    foreign.confirm("TXN", datetime(2026, 10, 4))
    for payment in (pending, foreign):
        with pytest.raises(BusinessRuleError):
            fine.mark_paid(payment)
    assert fine.status is FineStatus.UNPAID


@pytest.mark.parametrize("amount", [0, -5, float("nan")])
def test_fine_amount_must_be_positive(amount):
    with pytest.raises(ValidationError):
        Fine("VIO", "USR", amount, TODAY, TODAY)


# --- zones, sessions and plates ------------------------------------------


def test_zone_rejects_invalid_configuration_without_changing():
    zone = ParkingZone("Zone A", 10, {PermitType.STAFF_ANNUAL})
    staff = {PermitType.STAFF_ANNUAL}
    for name, capacity, types in [("", 5, staff), ("B", 0, staff), ("B", 5, set())]:
        with pytest.raises(ValidationError):
            zone.configure(name, capacity, types, False, (0, 0))
    assert (zone.name, zone.capacity) == ("Zone A", 10)


def test_zone_occupancy_cannot_become_negative():
    with pytest.raises(BusinessRuleError):
        ParkingZone("Zone A", 10, {PermitType.STAFF_ANNUAL}).decrement_occupancy()


def test_session_cannot_be_closed_twice():
    entry = datetime(2026, 10, 4, 9)
    session = ParkingSession("ABC 1", "ZON", "GAT", entry, entry + timedelta(hours=14))
    session.close(entry + timedelta(minutes=90))
    assert session.get_duration_minutes(entry + timedelta(days=1)) == 90
    with pytest.raises(InvalidTransitionError):
        session.close(entry)


def test_permit_stay_ends_at_the_next_closing_time():
    permit = make_permit(PermitStatus.ACTIVE)
    assert permit.allowed_until(datetime(2026, 10, 4, 9)) == datetime(2026, 10, 4, 23)
    assert permit.allowed_until(datetime(2026, 10, 4, 23, 30)) == datetime(2026, 10, 5, 23)


def test_visitor_pass_allows_one_entry_and_one_exit():
    visitor_pass = VisitorPass("USR", Visitor("Omar", "01012345678", "VIS 1"), TODAY)
    visitor_pass.record_entry()
    assert visitor_pass.denial_reason(TODAY) == "Visitor pass was already used"
    visitor_pass.record_exit()
    with pytest.raises(InvalidTransitionError):
        visitor_pass.record_entry()


@pytest.mark.parametrize(
    ("typed", "stored"),
    [("abc1234", "ABC 1234"), (" ABC-1234 ", "ABC 1234"), ("س ج د ١٢٣٤", "سجد 1234")],
)
def test_plates_are_normalized(typed, stored):
    assert normalize_plate(typed) == stored


@pytest.mark.parametrize("plate", ["", "12#", "1234", "ABC", "ABC 12345", "A 1", "ABC 12; DROP"])
def test_invalid_plates_are_refused(plate):
    with pytest.raises(ValidationError):
        normalize_plate(plate)


# --- dates ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "end"),
    [
        (date(2026, 9, 20), date(2027, 1, 31)),
        (date(2027, 1, 31), date(2027, 1, 31)),
        (date(2027, 2, 1), date(2027, 6, 30)),
        (date(2027, 7, 1), date(2027, 8, 31)),
    ],
)
def test_semester_end(day, end):
    assert semester_end(day) == end


def test_friday_and_saturday_are_not_working_days():
    thursday = date(2026, 10, 8)
    assert working_days_between(thursday, date(2026, 10, 10)) == 0
    assert working_days_between(thursday, date(2026, 10, 12)) == 2


# --- audit chain ---------------------------------------------------------


def test_audit_chain_detects_changed_and_missing_entries():
    moment = datetime(2026, 10, 4)
    first = AuditLogEntry(1, "A", "admin", moment, "one", AuditLogEntry.GENESIS_HASH)
    second = AuditLogEntry(2, "B", "admin", moment, "two", first.entry_hash)
    assert first.follows(None)
    assert second.follows(first)
    assert not replace(second, details="changed").follows(first)
    assert not second.follows(None)
