"""ParkingSession and its lifecycle (state diagram 14.2)."""
from datetime import datetime

from ..errors import InvalidTransitionError
from .common import new_id
from .enums import SessionStatus


class ParkingSession:
    """One stay of one vehicle in one zone."""

    def __init__(
        self,
        plate_number: str,
        zone_id: str,
        gate_id: str,
        entry_time: datetime,
        allowed_until: datetime,
        *,
        credential_id: str | None = None,
        is_manual_override: bool = False,
        session_id: str | None = None,
        exit_time: datetime | None = None,
        status: SessionStatus = SessionStatus.ACTIVE,
    ) -> None:
        self._session_id = session_id or new_id("SES")
        self._plate_number = plate_number
        self._zone_id = zone_id
        self._gate_id = gate_id
        self._entry_time = entry_time
        self._allowed_until = allowed_until
        self._credential_id = credential_id
        self._is_manual_override = is_manual_override
        self._exit_time = exit_time
        self._status = status

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def plate_number(self) -> str:
        return self._plate_number

    @property
    def zone_id(self) -> str:
        return self._zone_id

    @property
    def gate_id(self) -> str:
        return self._gate_id

    @property
    def entry_time(self) -> datetime:
        return self._entry_time

    @property
    def allowed_until(self) -> datetime:
        return self._allowed_until

    @property
    def credential_id(self) -> str | None:
        """Permit or visitor pass that authorized the stay; None after some overrides."""
        return self._credential_id

    @property
    def is_manual_override(self) -> bool:
        return self._is_manual_override

    @property
    def exit_time(self) -> datetime | None:
        return self._exit_time

    @property
    def status(self) -> SessionStatus:
        return self._status

    def is_past_allowed_time(self, now: datetime) -> bool:
        return now > self._allowed_until

    def mark_overstayed(self) -> None:
        if self._status is not SessionStatus.ACTIVE:
            raise InvalidTransitionError("Only an active session can become overstayed.")
        self._status = SessionStatus.OVERSTAYED

    def close(self, exit_time: datetime) -> None:
        if self._status is SessionStatus.CLOSED:
            raise InvalidTransitionError("The parking session is already closed.")
        self._exit_time = exit_time
        self._status = SessionStatus.CLOSED

    def get_duration_minutes(self, now: datetime) -> int:
        """Length of the stay; up to `now` while the vehicle is still parked."""
        return int(((self._exit_time or now) - self._entry_time).total_seconds() // 60)
