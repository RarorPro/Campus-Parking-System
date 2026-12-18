"""ParkingPermit and its lifecycle (state diagram 14.1)."""
import secrets
from datetime import date, datetime

from ..errors import InvalidTransitionError
from .common import new_id, require_text
from .credential import AccessCredential, next_closing_time
from .enums import PermitStatus, PermitType, SuspensionCause
from .zone import ParkingZone

OPEN_STATUSES = frozenset(
    {PermitStatus.PENDING, PermitStatus.ACTIVE, PermitStatus.SUSPENDED}
)


class ParkingPermit(AccessCredential):
    """Digital permit of one vehicle. All status changes go through its methods."""

    def __init__(
        self,
        vehicle_id: str,
        member_id: str,
        plate_number: str,
        permit_type: PermitType,
        application_date: date,
        *,
        permit_id: str | None = None,
        status: PermitStatus = PermitStatus.PENDING,
        start_date: date | None = None,
        expiry_date: date | None = None,
        qr_code: str | None = None,
        decision_reason: str | None = None,
        suspension_cause: SuspensionCause | None = None,
        is_reminder_sent: bool = False,
    ) -> None:
        super().__init__(plate_number, qr_code)
        self._permit_id = permit_id or new_id("PRM")
        self._vehicle_id = vehicle_id
        self._member_id = member_id
        self._type = permit_type
        self._application_date = application_date
        self._status = status
        self._start_date = start_date
        self._expiry_date = expiry_date
        self._decision_reason = decision_reason
        self._suspension_cause = suspension_cause
        self._is_reminder_sent = is_reminder_sent

    @property
    def permit_id(self) -> str:
        return self._permit_id

    @property
    def credential_id(self) -> str:
        return self._permit_id

    @property
    def vehicle_id(self) -> str:
        return self._vehicle_id

    @property
    def member_id(self) -> str:
        return self._member_id

    @property
    def type(self) -> PermitType:
        return self._type

    @property
    def status(self) -> PermitStatus:
        return self._status

    @property
    def application_date(self) -> date:
        return self._application_date

    @property
    def start_date(self) -> date | None:
        return self._start_date

    @property
    def expiry_date(self) -> date | None:
        return self._expiry_date

    @property
    def decision_reason(self) -> str | None:
        return self._decision_reason

    @property
    def suspension_cause(self) -> SuspensionCause | None:
        return self._suspension_cause

    @property
    def is_reminder_sent(self) -> bool:
        return self._is_reminder_sent

    @property
    def is_open(self) -> bool:
        """Pending, active or suspended: blocks another application (BR2)."""
        return self._status in OPEN_STATUSES

    # --- lifecycle -------------------------------------------------------

    def approve(self, start_date: date, expiry_date: date) -> None:
        self._require_status("approve", PermitStatus.PENDING)
        self._status = PermitStatus.ACTIVE
        self._start_date = start_date
        self._expiry_date = expiry_date
        self._qr_code = self._generate_qr_code()

    def reject(self, reason: str) -> None:
        self._require_status("reject", PermitStatus.PENDING)
        self._decision_reason = require_text(reason, "A rejection reason")
        self._status = PermitStatus.REJECTED

    def suspend(self, reason: str, cause: SuspensionCause) -> None:
        self._require_status("suspend", PermitStatus.ACTIVE)
        self._decision_reason = require_text(reason, "A suspension reason")
        self._suspension_cause = cause
        self._status = PermitStatus.SUSPENDED

    def reactivate(self, today: date) -> None:
        self._require_status("reactivate", PermitStatus.SUSPENDED)
        if today > self._expiry_date:
            raise InvalidTransitionError("The permit has expired; apply for a new one.")
        self._status = PermitStatus.ACTIVE
        self._suspension_cause = None
        self._decision_reason = None

    def revoke(self, reason: str) -> None:
        self._require_status("revoke", PermitStatus.ACTIVE, PermitStatus.SUSPENDED)
        self._decision_reason = require_text(reason, "A revocation reason")
        self._status = PermitStatus.REVOKED

    def expire(self) -> None:
        self._require_status("expire", PermitStatus.ACTIVE, PermitStatus.SUSPENDED)
        self._status = PermitStatus.EXPIRED

    def mark_reminder_sent(self) -> None:
        self._is_reminder_sent = True

    # --- AccessCredential ------------------------------------------------

    def denial_reason(self, on_date: date) -> str | None:
        if self._status is not PermitStatus.ACTIVE:
            return f"Permit is {self._status.label.lower()}"
        if on_date > self._expiry_date:
            return "Permit is expired"
        if on_date < self._start_date:
            return "Permit is not valid yet"
        return None

    def accepted_by(self, zone: ParkingZone) -> bool:
        return zone.accepts(self._type)

    def allowed_until(self, entry_time: datetime) -> datetime:
        return next_closing_time(entry_time)

    def record_entry(self) -> None:
        """A permit can be used any number of times, so nothing changes."""

    def record_exit(self) -> None:
        """A permit can be used any number of times, so nothing changes."""

    # --- internals -------------------------------------------------------

    @staticmethod
    def _generate_qr_code() -> str:
        """An unguessable token; the QR image shown to the driver encodes it."""
        return f"CPMS-P-{secrets.token_urlsafe(16)}"

    def _require_status(self, action: str, *allowed: PermitStatus) -> None:
        if self._status not in allowed:
            raise InvalidTransitionError(
                f"Cannot {action} a permit that is {self._status.label.lower()}."
            )
