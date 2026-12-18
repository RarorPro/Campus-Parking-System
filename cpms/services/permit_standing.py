"""Keeps permits in step with fines (BR4): overdue suspends, full payment reactivates."""
from ..models import PermitStatus, SuspensionCause
from ..repositories.interfaces import IPermitRepository, IUserRepository
from .interfaces import Clock
from .support import Notifier


class PermitStandingPolicy:
    """The only place that links the fine lifecycle to the permit lifecycle."""

    def __init__(
        self,
        permits: IPermitRepository,
        users: IUserRepository,
        notifier: Notifier,
        clock: Clock,
    ) -> None:
        self._permits = permits
        self._users = users
        self._notifier = notifier
        self._clock = clock

    def suspend_for_overdue_fine(self, member_id: str) -> None:
        for permit in self._permits.find_by_member(member_id):
            if permit.status is PermitStatus.ACTIVE:
                permit.suspend("Overdue fine", SuspensionCause.OVERDUE_FINE)
                self._permits.save(permit)
                self._notifier.notify_user(
                    member_id,
                    f"Your permit for {permit.plate_number} is suspended until your "
                    "overdue fines are paid.",
                )

    def reactivate_if_settled(self, member_id: str) -> None:
        """Lift fine-related suspensions only; an administrator's decision stays."""
        today = self._clock.today()
        if self._users.find_by_id(member_id).has_outstanding_fines(today):
            return
        for permit in self._permits.find_by_member(member_id):
            if (
                permit.status is PermitStatus.SUSPENDED
                and permit.suspension_cause is SuspensionCause.OVERDUE_FINE
                and today <= permit.expiry_date
            ):
                permit.reactivate(today)
                self._permits.save(permit)
                self._notifier.notify_user(
                    member_id, f"Your permit for {permit.plate_number} is active again."
                )
