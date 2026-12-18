"""RegistrationController: vehicles and permits (FR2-FR5)."""
from dataclasses import dataclass
from datetime import date, timedelta

from ..errors import BusinessRuleError, NotFoundError
from ..models import (
    ParkingPermit,
    Permission,
    PermitStatus,
    SuspensionCause,
    UniversityMember,
    UserRole,
    Vehicle,
)
from ..models.common import working_days_between
from ..repositories.interfaces import (
    IPermitRepository,
    ISessionRepository,
    IUnitOfWork,
    IUserRepository,
    IVehicleRepository,
)
from ..services.interfaces import Clock, IMembershipDirectory
from ..services.support import AccessPolicy, AuditTrail, Notifier


@dataclass(frozen=True)
class PermitApplication:
    """A permit together with what the administrator needs to see about it."""

    permit: ParkingPermit
    applicant: UniversityMember
    vehicle: Vehicle
    is_late: bool


class RegistrationController:
    REVIEW_LIMIT_WORKING_DAYS = 2
    REMINDER_DAYS = 7

    def __init__(
        self,
        users: IUserRepository,
        vehicles: IVehicleRepository,
        permits: IPermitRepository,
        sessions: ISessionRepository,
        directory: IMembershipDirectory,
        access: AccessPolicy,
        notifier: Notifier,
        audit: AuditTrail,
        work: IUnitOfWork,
        clock: Clock,
    ) -> None:
        self._users = users
        self._vehicles = vehicles
        self._permits = permits
        self._sessions = sessions
        self._directory = directory
        self._access = access
        self._notifier = notifier
        self._audit = audit
        self._work = work
        self._clock = clock

    # --- vehicles (FR2) --------------------------------------------------

    def register_vehicle(
        self, member_id: str, plate: str, make: str, model: str, color: str
    ) -> Vehicle:
        with self._work.transaction():
            member = self._access.authorize_member(member_id)
            vehicle = Vehicle(member.user_id, plate, make, model, color)
            if self._vehicles.find_active_by_plate(vehicle.plate_number):
                raise BusinessRuleError(
                    f"Plate {vehicle.plate_number} is already registered in CPMS."
                )
            if not member.can_register_vehicle():
                raise BusinessRuleError(
                    f"Vehicle limit reached: a member may have at most "
                    f"{member.MAX_ACTIVE_VEHICLES} active vehicles."
                )
            self._require_active_membership(member)
            self._vehicles.save(vehicle)
            return vehicle

    def remove_vehicle(self, member_id: str, vehicle_id: str) -> None:
        """Deactivate a vehicle; its open permit ends with it."""
        with self._work.transaction():
            member = self._access.authorize_member(member_id)
            vehicle = self._get_own_vehicle(member, vehicle_id)
            if self._sessions.find_open_by_plate(vehicle.plate_number):
                raise BusinessRuleError("The vehicle is still parked on campus.")
            permit = vehicle.get_open_permit()
            if permit:
                reason = "Vehicle removed by its owner"
                if permit.status is PermitStatus.PENDING:
                    permit.reject(reason)
                else:
                    permit.revoke(reason)
                self._permits.save(permit)
                self._audit.record("PERMIT_CLOSED", member.email, f"{permit.permit_id}: {reason}")
            vehicle.deactivate()
            self._vehicles.save(vehicle)

    # --- permit applications (FR3, FR4) ----------------------------------

    def apply_for_permit(self, member_id: str, vehicle_id: str) -> ParkingPermit:
        with self._work.transaction():
            member = self._access.authorize_member(member_id)
            vehicle = self._get_own_vehicle(member, vehicle_id)
            today = self._clock.today()
            if member.has_outstanding_fines(today):
                raise BusinessRuleError("Application refused: you have an overdue fine.")
            open_permit = vehicle.get_open_permit()
            if open_permit:
                raise BusinessRuleError(
                    f"This vehicle already has a permit that is {open_permit.status.label.lower()}."
                )
            self._require_active_membership(member)
            permit = ParkingPermit(
                vehicle_id=vehicle.vehicle_id,
                member_id=member.user_id,
                plate_number=vehicle.plate_number,
                permit_type=member.get_eligible_permit_type(),
                application_date=today,
            )
            self._permits.save(permit)
            self._notifier.notify_role(
                UserRole.ADMIN, f"New permit application {permit.permit_id} from {member.name}."
            )
            return permit

    def review_application(
        self, permit_id: str, admin_id: str, approved: bool, reason: str = ""
    ) -> ParkingPermit:
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.REVIEW_PERMITS)
            permit = self._get_permit(permit_id)
            if approved:
                self._approve(permit)
                message = (
                    f"Your permit for {permit.plate_number} is approved and valid until "
                    f"{permit.expiry_date:%d %b %Y}."
                )
            else:
                permit.reject(reason)
                message = (
                    f"Your permit application for {permit.plate_number} was rejected: "
                    f"{permit.decision_reason}"
                )
            self._save_decision(permit, admin.email, message)
            return permit

    # --- lifecycle management (FR5) --------------------------------------

    def suspend_permit(self, permit_id: str, admin_id: str, reason: str) -> None:
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.REVIEW_PERMITS)
            permit = self._get_permit(permit_id)
            permit.suspend(reason, SuspensionCause.ADMINISTRATOR)
            message = (
                f"Your permit for {permit.plate_number} was suspended: {permit.decision_reason}"
            )
            self._save_decision(permit, admin.email, message)

    def reactivate_permit(self, permit_id: str, admin_id: str) -> None:
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.REVIEW_PERMITS)
            permit = self._get_permit(permit_id)
            self._require_no_overdue_fine(permit.member_id)
            permit.reactivate(self._clock.today())
            message = f"Your permit for {permit.plate_number} is active again."
            self._save_decision(permit, admin.email, message)

    def revoke_permit(self, permit_id: str, admin_id: str, reason: str) -> None:
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.REVIEW_PERMITS)
            permit = self._get_permit(permit_id)
            permit.revoke(reason)
            message = f"Your permit for {permit.plate_number} was revoked: {permit.decision_reason}"
            self._save_decision(permit, admin.email, message)

    def expire_due_permits(self, today: date) -> int:
        with self._work.transaction():
            due = [
                permit
                for permit in self._permits.find_by_status(
                    PermitStatus.ACTIVE, PermitStatus.SUSPENDED
                )
                if today > permit.expiry_date
            ]
            for permit in due:
                permit.expire()
                self._permits.save(permit)
                self._notifier.notify_user(
                    permit.member_id,
                    f"Your permit for {permit.plate_number} has expired. "
                    "Apply again to renew it.",
                )
            return len(due)

    def send_expiry_reminders(self, today: date) -> int:
        """Remind once, 7 days before expiry (or later, if the job did not run that day)."""
        with self._work.transaction():
            limit = today + timedelta(days=self.REMINDER_DAYS)
            due = [
                permit
                for permit in self._permits.find_by_status(PermitStatus.ACTIVE)
                if today <= permit.expiry_date <= limit and not permit.is_reminder_sent
            ]
            for permit in due:
                permit.mark_reminder_sent()
                self._permits.save(permit)
                self._notifier.notify_user(
                    permit.member_id,
                    f"Your permit for {permit.plate_number} expires on "
                    f"{permit.expiry_date:%d %b %Y}.",
                )
            return len(due)

    def escalate_late_applications(self) -> int:
        """Remind administrators of applications older than two working days (BR3)."""
        late = sum(application.is_late for application in self._list_pending())
        if late:
            self._notifier.notify_role(
                UserRole.ADMIN, f"{late} permit application(s) are waiting for over 2 working days."
            )
        return late

    # --- queries ---------------------------------------------------------

    def list_vehicles(self, member_id: str) -> list[Vehicle]:
        return self._access.authorize_member(member_id).get_vehicles()

    def get_member_permit(self, member_id: str, permit_id: str) -> ParkingPermit:
        self._access.authorize_member(member_id)
        permit = self._get_permit(permit_id)
        if permit.member_id != member_id:
            raise NotFoundError("Permit not found.")
        return permit

    def list_pending(self, admin_id: str) -> list[PermitApplication]:
        self._access.authorize(admin_id, Permission.REVIEW_PERMITS)
        return self._list_pending()

    def list_issued(self, admin_id: str) -> list[PermitApplication]:
        """Permits the administrator can still suspend, reactivate or revoke."""
        self._access.authorize(admin_id, Permission.REVIEW_PERMITS)
        permits = self._permits.find_by_status(PermitStatus.ACTIVE, PermitStatus.SUSPENDED)
        return [self._describe(permit) for permit in permits]

    # --- internals -------------------------------------------------------

    def _approve(self, permit: ParkingPermit) -> None:
        self._require_no_overdue_fine(permit.member_id)
        member = self._users.find_by_id(permit.member_id)
        today = self._clock.today()
        permit.approve(today, member.calculate_permit_expiry(today))

    def _save_decision(self, permit: ParkingPermit, actor: str, message: str) -> None:
        self._permits.save(permit)
        details = f"{permit.permit_id} ({permit.plate_number})"
        if permit.decision_reason:
            details += f": {permit.decision_reason}"
        self._audit.record(f"PERMIT_{permit.status.value}", actor, details)
        self._notifier.notify_user(permit.member_id, message)

    def _require_no_overdue_fine(self, member_id: str) -> None:
        if self._users.find_by_id(member_id).has_outstanding_fines(self._clock.today()):
            raise BusinessRuleError("The member has an overdue fine that must be paid first.")

    def _require_active_membership(self, member: UniversityMember) -> None:
        if not self._directory.verify_member(member.university_id):
            raise BusinessRuleError("Request refused: you are not active in SIS/HR.")

    def _get_permit(self, permit_id: str) -> ParkingPermit:
        permit = self._permits.find_by_id(permit_id)
        if permit is None:
            raise NotFoundError("Permit not found.")
        return permit

    @staticmethod
    def _get_own_vehicle(member: UniversityMember, vehicle_id: str) -> Vehicle:
        for vehicle in member.get_vehicles():
            if vehicle.vehicle_id == vehicle_id:
                return vehicle
        raise NotFoundError("Vehicle not found.")

    def _list_pending(self) -> list[PermitApplication]:
        return [self._describe(p) for p in self._permits.find_by_status(PermitStatus.PENDING)]

    def _describe(self, permit: ParkingPermit) -> PermitApplication:
        waited = working_days_between(permit.application_date, self._clock.today())
        return PermitApplication(
            permit=permit,
            applicant=self._users.find_by_id(permit.member_id),
            vehicle=self._vehicles.find_by_id(permit.vehicle_id),
            is_late=permit.status is PermitStatus.PENDING
            and waited > self.REVIEW_LIMIT_WORKING_DAYS,
        )
