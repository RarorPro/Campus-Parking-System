"""EnforcementController: violations, fines, payments and appeals (FR10-FR12)."""
from dataclasses import dataclass
from datetime import date, timedelta

from ..errors import ConfirmationRequiredError, ExternalServiceError, NotFoundError
from ..models import (
    Fine,
    FineStatus,
    ParkingSession,
    Payment,
    Permission,
    User,
    Violation,
    ViolationType,
)
from ..repositories.interfaces import (
    IFineRepository,
    IFineScheduleRepository,
    IPaymentRepository,
    ISessionRepository,
    IUnitOfWork,
    IUserRepository,
    IVehicleRepository,
    IViolationRepository,
    IVisitorPassRepository,
)
from ..services.interfaces import Clock, IOverstayRecorder, IPaymentGateway
from ..services.permit_standing import PermitStandingPolicy
from ..services.support import SYSTEM_ACTOR, AccessPolicy, AuditTrail, Notifier


@dataclass(frozen=True)
class FineDetails:
    """A fine with everything the pages show about it."""

    fine: Fine
    violation: Violation
    member: User
    payments: list[Payment]
    can_appeal: bool


class EnforcementController(IOverstayRecorder):
    PAYMENT_DUE_DAYS = 14
    DUPLICATE_WINDOW = timedelta(hours=1)

    def __init__(
        self,
        users: IUserRepository,
        vehicles: IVehicleRepository,
        passes: IVisitorPassRepository,
        sessions: ISessionRepository,
        violations: IViolationRepository,
        fines: IFineRepository,
        payments: IPaymentRepository,
        schedule: IFineScheduleRepository,
        gateway: IPaymentGateway,
        standing: PermitStandingPolicy,
        access: AccessPolicy,
        notifier: Notifier,
        audit: AuditTrail,
        work: IUnitOfWork,
        clock: Clock,
    ) -> None:
        self._users = users
        self._vehicles = vehicles
        self._passes = passes
        self._sessions = sessions
        self._violations = violations
        self._fines = fines
        self._payments = payments
        self._schedule = schedule
        self._gateway = gateway
        self._standing = standing
        self._access = access
        self._notifier = notifier
        self._audit = audit
        self._work = work
        self._clock = clock

    # --- violations (FR10) -----------------------------------------------

    def record_violation(
        self,
        officer_id: str,
        plate: str,
        violation_type: ViolationType,
        location: str,
        evidence_photo: str | None = None,
        is_duplicate_confirmed: bool = False,
    ) -> Violation:
        with self._work.transaction():
            officer = self._access.authorize(officer_id, Permission.RECORD_VIOLATION)
            now = self._clock.now()
            violation = Violation(
                plate,
                violation_type,
                location,
                recorded_at=now,
                recorded_by=officer.email,
                evidence_photo=evidence_photo,
            )
            if not is_duplicate_confirmed and self._violations.exists_since(
                violation.plate_number, violation_type, now - self.DUPLICATE_WINDOW
            ):
                raise ConfirmationRequiredError(
                    "The same violation was recorded for this plate within the last hour."
                )
            session = self._sessions.find_open_by_plate(violation.plate_number)
            parked_since = session.entry_time.date() if session else now.date()
            self._register(violation, parked_since)
            return violation

    def record_overstay(self, session: ParkingSession, location: str) -> None:
        violation = Violation(
            session.plate_number,
            ViolationType.OVERSTAY,
            location,
            recorded_at=self._clock.now(),
            recorded_by=SYSTEM_ACTOR,
        )
        self._register(violation, session.entry_time.date())

    # --- payment (FR11) --------------------------------------------------

    def pay_fine(self, fine_id: str, member_id: str, card_token: str) -> Payment:
        """Charge the fine. A declined card returns a FAILED payment, not an error."""
        with self._work.transaction():
            fine = self._get_member_fine(fine_id, member_id)
            fine.require_payable()
            payment = Payment(fine.fine_id, fine.amount)
            try:
                reference = self._gateway.charge(fine.amount, fine.fine_id, card_token)
            except ExternalServiceError as error:
                payment.fail(str(error))
                self._payments.save(payment)
                self._notifier.notify_user(
                    member_id, f"Payment of fine {fine.fine_id} failed: {error}."
                )
                return payment
            payment.confirm(reference, self._clock.now())
            fine.mark_paid(payment)
            self._payments.save(payment)
            self._fines.save(fine)
            self._notifier.notify_user(member_id, payment.get_receipt())
            self._standing.reactivate_if_settled(member_id)
            return payment

    def mark_overdue_fines(self, today: date) -> int:
        with self._work.transaction():
            overdue = [
                fine
                for fine in self._fines.find_by_status(FineStatus.UNPAID)
                if fine.is_overdue(today)
            ]
            for fine in overdue:
                fine.mark_overdue()
                self._fines.save(fine)
                self._notifier.notify_user(
                    fine.member_id, f"Fine {fine.fine_id} of {fine.amount:.2f} EGP is overdue."
                )
                self._standing.suspend_for_overdue_fine(fine.member_id)
            return len(overdue)

    # --- appeals (FR12) --------------------------------------------------

    def submit_appeal(self, fine_id: str, member_id: str, reason: str) -> None:
        with self._work.transaction():
            fine = self._get_member_fine(fine_id, member_id)
            fine.submit_appeal(reason, self._clock.today())
            self._fines.save(fine)

    def decide_appeal(self, fine_id: str, admin_id: str, accepted: bool) -> None:
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.DECIDE_APPEALS)
            fine = self._get_fine(fine_id)
            fine.resolve_appeal(accepted, self._clock.today())
            self._fines.save(fine)
            if accepted:
                message = f"Your appeal was accepted. Fine {fine.fine_id} is waived."
            else:
                message = (
                    f"Your appeal was rejected. Pay fine {fine.fine_id} by "
                    f"{fine.due_date:%d %b %Y}."
                )
            self._audit.record(
                "APPEAL_ACCEPTED" if accepted else "APPEAL_REJECTED", admin.email, fine.fine_id
            )
            self._notifier.notify_user(fine.member_id, message)

    # --- queries ---------------------------------------------------------

    def list_member_fines(self, member_id: str) -> list[FineDetails]:
        self._access.authorize_member(member_id)
        return [self._describe(fine) for fine in self._fines.find_by_member(member_id)]

    def get_member_fine(self, fine_id: str, member_id: str) -> FineDetails:
        return self._describe(self._get_member_fine(fine_id, member_id))

    def list_open_appeals(self, admin_id: str) -> list[FineDetails]:
        self._access.authorize(admin_id, Permission.DECIDE_APPEALS)
        return [self._describe(f) for f in self._fines.find_by_status(FineStatus.UNDER_APPEAL)]

    def list_recent_violations(self, officer_id: str) -> list[tuple[Violation, Fine | None]]:
        self._access.authorize(officer_id, Permission.RECORD_VIOLATION)
        return [
            (violation, self._fines.find_by_violation(violation.violation_id))
            for violation in self._violations.find_recent(50)
        ]

    def get_evidence_photo(self, violation_id: str, user_id: str) -> str:
        """File name of the photo, for officers, administrators and the fined member."""
        violation = self._violations.find_by_id(violation_id)
        fine = self._fines.find_by_violation(violation_id)
        is_fined_member = fine is not None and fine.member_id == user_id
        if not is_fined_member:
            self._access.authorize(user_id, Permission.RECORD_VIOLATION)
        if violation is None or violation.evidence_photo is None:
            raise NotFoundError("Photo not found.")
        return violation.evidence_photo

    # --- internals -------------------------------------------------------

    def _register(self, violation: Violation, parked_since: date) -> None:
        """Save the violation and fine whoever is responsible for the vehicle."""
        member_id = self._find_responsible_member(violation.plate_number, parked_since)
        if member_id is None:
            violation.flag_for_follow_up()
            self._violations.save(violation)
            return
        self._violations.save(violation)
        fine = violation.issue_fine(
            member_id,
            self._schedule.get_amount(violation.type),
            violation.recorded_at.date() + timedelta(days=self.PAYMENT_DUE_DAYS),
        )
        self._fines.save(fine)
        self._notifier.notify_user(
            member_id,
            f"Fine of {fine.amount:.2f} EGP: {violation.get_description()}. "
            f"Pay by {fine.due_date:%d %b %Y}.",
        )

    def _find_responsible_member(self, plate: str, parked_since: date) -> str | None:
        """The owner of the vehicle, or the host if it belongs to a visitor (BR10)."""
        vehicle = self._vehicles.find_active_by_plate(plate)
        if vehicle:
            return vehicle.owner_id
        visitor_pass = self._passes.find_by_plate_and_date(plate, parked_since)
        return visitor_pass.host_id if visitor_pass else None

    def _get_fine(self, fine_id: str) -> Fine:
        fine = self._fines.find_by_id(fine_id)
        if fine is None:
            raise NotFoundError("Fine not found.")
        return fine

    def _get_member_fine(self, fine_id: str, member_id: str) -> Fine:
        self._access.authorize_member(member_id)
        fine = self._get_fine(fine_id)
        if fine.member_id != member_id:
            raise NotFoundError("Fine not found.")
        return fine

    def _describe(self, fine: Fine) -> FineDetails:
        return FineDetails(
            fine=fine,
            violation=self._violations.find_by_id(fine.violation_id),
            member=self._users.find_by_id(fine.member_id),
            payments=self._payments.find_by_fine(fine.fine_id),
            can_appeal=fine.can_appeal(self._clock.today()),
        )
