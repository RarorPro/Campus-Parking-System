"""Fine and Payment (state diagram 14.3)."""
from datetime import date, datetime, timedelta

from ..errors import BusinessRuleError, InvalidTransitionError, ValidationError
from .common import new_id, require_text
from .enums import FineStatus, PaymentStatus


class Payment:
    """One payment attempt. Only the gateway reference is kept (BR12)."""

    def __init__(
        self,
        fine_id: str,
        amount: float,
        *,
        payment_id: str | None = None,
        paid_at: datetime | None = None,
        transaction_ref: str | None = None,
        status: PaymentStatus = PaymentStatus.PENDING,
        failure_reason: str | None = None,
    ) -> None:
        self._payment_id = payment_id or new_id("PAY")
        self._fine_id = fine_id
        self._amount = amount
        self._paid_at = paid_at
        self._transaction_ref = transaction_ref
        self._status = status
        self._failure_reason = failure_reason

    @property
    def payment_id(self) -> str:
        return self._payment_id

    @property
    def fine_id(self) -> str:
        return self._fine_id

    @property
    def amount(self) -> float:
        return self._amount

    @property
    def paid_at(self) -> datetime | None:
        return self._paid_at

    @property
    def transaction_ref(self) -> str | None:
        return self._transaction_ref

    @property
    def status(self) -> PaymentStatus:
        return self._status

    @property
    def failure_reason(self) -> str | None:
        return self._failure_reason

    def confirm(self, transaction_ref: str, paid_at: datetime) -> None:
        self._require_pending()
        self._transaction_ref = transaction_ref
        self._paid_at = paid_at
        self._status = PaymentStatus.SUCCESS

    def fail(self, reason: str) -> None:
        self._require_pending()
        self._failure_reason = reason
        self._status = PaymentStatus.FAILED

    def get_receipt(self) -> str:
        if self._status is not PaymentStatus.SUCCESS:
            raise BusinessRuleError("Only a successful payment has a receipt.")
        return (
            f"Receipt {self._payment_id}: {self._amount:.2f} EGP paid on "
            f"{self._paid_at:%d %b %Y %H:%M}, reference {self._transaction_ref}."
        )

    def _require_pending(self) -> None:
        if self._status is not PaymentStatus.PENDING:
            raise InvalidTransitionError("The payment was already processed.")


class Fine:
    """Amount owed by a member because of a violation."""

    APPEAL_WINDOW_DAYS = 7
    MIN_DAYS_AFTER_REJECTED_APPEAL = 7

    def __init__(
        self,
        violation_id: str,
        member_id: str,
        amount: float,
        issue_date: date,
        due_date: date,
        *,
        fine_id: str | None = None,
        status: FineStatus = FineStatus.UNPAID,
        appeal_reason: str | None = None,
    ) -> None:
        if not amount > 0:
            raise ValidationError("A fine amount must be greater than zero.")
        self._fine_id = fine_id or new_id("FIN")
        self._violation_id = violation_id
        self._member_id = member_id
        self._amount = amount
        self._issue_date = issue_date
        self._due_date = due_date
        self._status = status
        self._appeal_reason = appeal_reason

    @property
    def fine_id(self) -> str:
        return self._fine_id

    @property
    def violation_id(self) -> str:
        return self._violation_id

    @property
    def member_id(self) -> str:
        return self._member_id

    @property
    def amount(self) -> float:
        return self._amount

    @property
    def issue_date(self) -> date:
        return self._issue_date

    @property
    def due_date(self) -> date:
        return self._due_date

    @property
    def status(self) -> FineStatus:
        return self._status

    @property
    def appeal_reason(self) -> str | None:
        return self._appeal_reason

    @property
    def is_payable(self) -> bool:
        return self._status in (FineStatus.UNPAID, FineStatus.OVERDUE)

    def is_overdue(self, today: date) -> bool:
        """Overdue already, or unpaid with a due date that has passed (BR8)."""
        return self._status is FineStatus.OVERDUE or (
            self._status is FineStatus.UNPAID and today > self._due_date
        )

    def mark_overdue(self) -> None:
        if self._status is not FineStatus.UNPAID:
            raise InvalidTransitionError("Only an unpaid fine can become overdue.")
        self._status = FineStatus.OVERDUE

    def mark_paid(self, payment: Payment) -> None:
        self.require_payable()
        if payment.status is not PaymentStatus.SUCCESS or payment.fine_id != self._fine_id:
            raise BusinessRuleError("A confirmed payment for this fine is required.")
        self._status = FineStatus.PAID

    def require_payable(self) -> None:
        if not self.is_payable:
            raise InvalidTransitionError(
                f"This fine cannot be paid because it is {self._status.label.lower()}."
            )

    def can_appeal(self, today: date) -> bool:
        return self._appeal_refusal(today) is None

    def submit_appeal(self, reason: str, today: date) -> None:
        """One appeal, within 7 days of issue, while the fine is unpaid (BR9)."""
        refusal = self._appeal_refusal(today)
        if refusal:
            raise BusinessRuleError(refusal)
        self._appeal_reason = require_text(reason, "An appeal reason", 500)
        self._status = FineStatus.UNDER_APPEAL

    def resolve_appeal(self, accepted: bool, today: date) -> None:
        if self._status is not FineStatus.UNDER_APPEAL:
            raise InvalidTransitionError("This fine has no open appeal.")
        if accepted:
            self._status = FineStatus.WAIVED
            return
        earliest_due = today + timedelta(days=self.MIN_DAYS_AFTER_REJECTED_APPEAL)
        self._due_date = max(self._due_date, earliest_due)
        self._status = FineStatus.UNPAID

    def _appeal_refusal(self, today: date) -> str | None:
        if self._appeal_reason is not None:
            return "This fine was already appealed once."
        if self._status is not FineStatus.UNPAID:
            return f"A fine that is {self._status.label.lower()} cannot be appealed."
        if (today - self._issue_date).days > self.APPEAL_WINDOW_DAYS:
            return f"The {self.APPEAL_WINDOW_DAYS}-day appeal window has closed."
        return None
