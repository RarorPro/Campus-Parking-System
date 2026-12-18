"""Visitor and VisitorPass (BR7: one date, one entry and one exit)."""
import re
import secrets
from datetime import date, datetime, time

from ..errors import InvalidTransitionError, ValidationError
from .common import new_id, require_text
from .credential import AccessCredential
from .enums import PassStatus
from .plate import normalize_plate
from .zone import ParkingZone

_PHONE_PATTERN = re.compile(r"\+?[0-9]{8,15}")


class Visitor:
    """A guest without an account (A2), represented by a record of the host."""

    def __init__(
        self, full_name: str, phone: str, plate_number: str, *, visitor_id: str | None = None
    ) -> None:
        self._visitor_id = visitor_id or new_id("VIS")
        self._full_name = require_text(full_name, "Visitor name", 100)
        self._phone = self._validate_phone(phone)
        self._plate_number = normalize_plate(plate_number)

    @property
    def visitor_id(self) -> str:
        return self._visitor_id

    @property
    def full_name(self) -> str:
        return self._full_name

    @property
    def phone(self) -> str:
        return self._phone

    @property
    def plate_number(self) -> str:
        return self._plate_number

    @staticmethod
    def _validate_phone(phone: str) -> str:
        digits = re.sub(r"[\s\-()]", "", phone or "")
        if not _PHONE_PATTERN.fullmatch(digits):
            raise ValidationError("Enter a valid mobile number (8 to 15 digits).")
        return digits


class VisitorPass(AccessCredential):
    """Single-day, single-entry QR pass created by a host member."""

    def __init__(
        self,
        host_id: str,
        visitor: Visitor,
        visit_date: date,
        purpose: str = "",
        *,
        pass_id: str | None = None,
        qr_code: str | None = None,
        status: PassStatus = PassStatus.ISSUED,
    ) -> None:
        super().__init__(visitor.plate_number, qr_code or self._generate_qr_code())
        self._pass_id = pass_id or new_id("PAS")
        self._host_id = host_id
        self._visitor = visitor
        self._visit_date = visit_date
        self._purpose = purpose.strip()[:200]
        self._status = status

    @property
    def pass_id(self) -> str:
        return self._pass_id

    @property
    def credential_id(self) -> str:
        return self._pass_id

    @property
    def host_id(self) -> str:
        return self._host_id

    @property
    def visitor(self) -> Visitor:
        return self._visitor

    @property
    def visit_date(self) -> date:
        return self._visit_date

    @property
    def purpose(self) -> str:
        return self._purpose

    @property
    def status(self) -> PassStatus:
        return self._status

    def cancel(self) -> None:
        self._change_status("cancel", PassStatus.ISSUED, PassStatus.CANCELLED)

    def expire(self) -> None:
        self._change_status("expire", PassStatus.ISSUED, PassStatus.EXPIRED)

    # --- AccessCredential ------------------------------------------------

    def denial_reason(self, on_date: date) -> str | None:
        if self._status is PassStatus.ISSUED:
            if on_date == self._visit_date:
                return None
            return f"Visitor pass is only valid on {self._visit_date:%d %b %Y}"
        if self._status in (PassStatus.ENTERED, PassStatus.COMPLETED):
            return "Visitor pass was already used"
        return f"Visitor pass is {self._status.label.lower()}"

    def accepted_by(self, zone: ParkingZone) -> bool:
        return zone.is_visitor_zone

    def allowed_until(self, entry_time: datetime) -> datetime:
        return datetime.combine(entry_time.date(), time(23, 59, 59))

    def record_entry(self) -> None:
        self._change_status("enter with", PassStatus.ISSUED, PassStatus.ENTERED)

    def record_exit(self) -> None:
        self._change_status("complete", PassStatus.ENTERED, PassStatus.COMPLETED)

    # --- internals -------------------------------------------------------

    @staticmethod
    def _generate_qr_code() -> str:
        return f"CPMS-V-{secrets.token_urlsafe(16)}"

    def _change_status(self, action: str, required: PassStatus, new: PassStatus) -> None:
        if self._status is not required:
            raise InvalidTransitionError(
                f"Cannot {action} a visitor pass that is {self._status.label.lower()}."
            )
        self._status = new
