"""VisitorController: visitor pre-registration and walk-ins (FR9)."""
from collections.abc import Callable
from datetime import date, timedelta

from ..errors import BusinessRuleError, NotFoundError, ValidationError
from ..models import Permission, UniversityMember, Visitor, VisitorPass
from ..repositories.interfaces import IUnitOfWork, IUserRepository, IVisitorPassRepository
from ..services.interfaces import Clock
from ..services.support import AccessPolicy, AuditTrail, Notifier


class VisitorController:
    MAX_VISITORS_PER_HOST_PER_DAY = 3
    MAX_DAYS_AHEAD = 30

    def __init__(
        self,
        users: IUserRepository,
        passes: IVisitorPassRepository,
        access: AccessPolicy,
        notifier: Notifier,
        audit: AuditTrail,
        work: IUnitOfWork,
        clock: Clock,
        build_pass_link: Callable[[str], str],
    ) -> None:
        self._users = users
        self._passes = passes
        self._access = access
        self._notifier = notifier
        self._audit = audit
        self._work = work
        self._clock = clock
        self._build_pass_link = build_pass_link

    def register_visitor(
        self, host_id: str, name: str, phone: str, plate: str, visit_date: date, purpose: str = ""
    ) -> VisitorPass:
        """A member invites a visitor."""
        with self._work.transaction():
            host = self._access.authorize_member(host_id)
            return self._issue_pass(host, Visitor(name, phone, plate), visit_date, purpose)

    def register_walk_in(
        self,
        officer_id: str,
        host_university_id: str,
        name: str,
        phone: str,
        plate: str,
        purpose: str = "",
    ) -> VisitorPass:
        """A security officer registers a visitor for today on behalf of a named host."""
        with self._work.transaction():
            officer = self._access.authorize(officer_id, Permission.REGISTER_WALK_IN)
            host = self._users.find_member_by_university_id(host_university_id)
            if host is None:
                raise NotFoundError("No member has this university ID.")
            visitor = Visitor(name, phone, plate)
            visitor_pass = self._issue_pass(host, visitor, self._clock.today(), purpose)
            self._audit.record(
                "WALK_IN_REGISTERED", officer.email, f"{visitor_pass.pass_id} for host {host.email}"
            )
            self._notifier.notify_user(
                host.user_id, f"Security registered {visitor.full_name} as your visitor today."
            )
            return visitor_pass

    def cancel_pass(self, host_id: str, pass_id: str) -> None:
        with self._work.transaction():
            visitor_pass = self.get_host_pass(host_id, pass_id)
            visitor_pass.cancel()
            self._passes.save(visitor_pass)
            self._notifier.send_sms(
                visitor_pass.visitor.phone,
                f"Your CPMS visitor pass for {visitor_pass.visit_date:%d %b %Y} was cancelled.",
            )

    def expire_unused_passes(self, today: date) -> int:
        with self._work.transaction():
            unused = self._passes.find_unused_before(today)
            for visitor_pass in unused:
                visitor_pass.expire()
                self._passes.save(visitor_pass)
            return len(unused)

    # --- queries ---------------------------------------------------------

    def list_passes(self, host_id: str) -> list[VisitorPass]:
        self._access.authorize_member(host_id)
        return self._passes.find_by_host(host_id)

    def get_host_pass(self, host_id: str, pass_id: str) -> VisitorPass:
        self._access.authorize_member(host_id)
        visitor_pass = self._passes.find_by_id(pass_id)
        if visitor_pass is None or visitor_pass.host_id != host_id:
            raise NotFoundError("Visitor pass not found.")
        return visitor_pass

    def get_public_pass(self, qr_code: str) -> VisitorPass:
        """The pass behind the private link sent to the visitor (UR6)."""
        visitor_pass = self._passes.find_by_qr(qr_code)
        if visitor_pass is None:
            raise NotFoundError("Visitor pass not found.")
        return visitor_pass

    # --- internals -------------------------------------------------------

    def _issue_pass(
        self, host: UniversityMember, visitor: Visitor, visit_date: date, purpose: str
    ) -> VisitorPass:
        today = self._clock.today()
        if not today <= visit_date <= today + timedelta(days=self.MAX_DAYS_AHEAD):
            raise ValidationError(
                f"The visit date must be between today and {self.MAX_DAYS_AHEAD} days ahead."
            )
        if (
            self._passes.count_for_host(host.user_id, visit_date)
            >= self.MAX_VISITORS_PER_HOST_PER_DAY
        ):
            raise BusinessRuleError(
                f"Daily visitor limit reached ({self.MAX_VISITORS_PER_HOST_PER_DAY} per host)."
            )
        existing = self._passes.find_by_plate_and_date(visitor.plate_number, visit_date)
        if existing and existing.denial_reason(visit_date) is None:
            raise BusinessRuleError("This plate already has a visitor pass for that date.")
        visitor_pass = VisitorPass(host.user_id, visitor, visit_date, purpose)
        self._passes.save(visitor_pass)
        self._notifier.send_sms(
            visitor.phone,
            f"{host.name} invited you to campus on {visit_date:%d %b %Y}. "
            f"Show this QR pass at the gate: {self._build_pass_link(visitor_pass.qr_code)}",
        )
        return visitor_pass
