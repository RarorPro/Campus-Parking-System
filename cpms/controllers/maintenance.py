"""MaintenanceController: the time-based rules that run once a day."""
from datetime import date

from ..models import Permission
from ..repositories.interfaces import ISettingsRepository, IUnitOfWork
from ..services.clock import DemoClock
from ..services.interfaces import Clock
from ..services.support import AccessPolicy, AuditTrail, Notifier
from .enforcement import EnforcementController
from .gate_access import GateAccessController
from .registration import RegistrationController
from .visitors import VisitorController


class MaintenanceController:
    _LAST_RUN = "daily_job_last_run"

    def __init__(
        self,
        registration: RegistrationController,
        visitors: VisitorController,
        gates: GateAccessController,
        enforcement: EnforcementController,
        settings: ISettingsRepository,
        access: AccessPolicy,
        notifier: Notifier,
        audit: AuditTrail,
        work: IUnitOfWork,
        clock: Clock,
    ) -> None:
        self._registration = registration
        self._visitors = visitors
        self._gates = gates
        self._enforcement = enforcement
        self._settings = settings
        self._access = access
        self._notifier = notifier
        self._audit = audit
        self._work = work
        self._clock = clock

    def run_if_due(self) -> None:
        """Mark overstays now, and run the daily job if it has not run today."""
        self._gates.mark_overstays(self._clock.now())
        if self._settings.get(self._LAST_RUN, "") != self._clock.today().isoformat():
            self.run_daily_job()

    def run_daily_job(self) -> dict[str, int]:
        """Apply every date-based rule and return how many records each one changed."""
        today: date = self._clock.today()
        with self._work.transaction():
            summary = {
                "permits expired": self._registration.expire_due_permits(today),
                "expiry reminders": self._registration.send_expiry_reminders(today),
                "late applications": self._registration.escalate_late_applications(),
                "fines overdue": self._enforcement.mark_overdue_fines(today),
                "passes expired": self._visitors.expire_unused_passes(today),
                "vehicles overstayed": self._gates.mark_overstays(self._clock.now()),
                "messages re-sent": self._notifier.retry_failed(),
            }
            self._settings.set(self._LAST_RUN, today.isoformat())
        return summary

    def advance_demo_clock(self, admin_id: str, days: int) -> dict[str, int]:
        """Demo mode only: jump ahead and apply the rules of the new date."""
        admin = self._access.authorize(admin_id, Permission.CONFIGURE_PARKING)
        if not isinstance(self._clock, DemoClock):
            raise RuntimeError("The demo clock is not enabled.")
        with self._work.transaction():
            self._clock.advance(days)
            self._audit.record("DEMO_CLOCK_ADVANCED", admin.email, f"{days} day(s)")
            return self.run_daily_job()
