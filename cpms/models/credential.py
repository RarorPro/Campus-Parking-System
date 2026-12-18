"""AccessCredential: what a driver can present at a gate."""
from abc import ABC, abstractmethod
from datetime import date, datetime, time, timedelta

from .zone import ParkingZone

CLOSING_TIME = time(23, 0)


def next_closing_time(moment: datetime) -> datetime:
    """The first campus closing time (23:00) after `moment`."""
    closing = datetime.combine(moment.date(), CLOSING_TIME)
    return closing if moment < closing else closing + timedelta(days=1)


class AccessCredential(ABC):
    """Common abstraction of ParkingPermit and VisitorPass.

    The gate controller only talks to this type, so a new kind of credential
    can be added without changing the entry/exit logic (OCP, LSP).
    """

    def __init__(self, plate_number: str, qr_code: str | None) -> None:
        self._plate_number = plate_number
        self._qr_code = qr_code

    @property
    def plate_number(self) -> str:
        return self._plate_number

    @property
    def qr_code(self) -> str | None:
        return self._qr_code

    def is_valid(self, on_date: date) -> bool:
        return self.denial_reason(on_date) is None

    @property
    @abstractmethod
    def credential_id(self) -> str:
        """Identifier stored with the parking session that this credential authorizes."""

    @abstractmethod
    def denial_reason(self, on_date: date) -> str | None:
        """Why the credential cannot be used on this date, or None if it can."""

    @abstractmethod
    def accepted_by(self, zone: ParkingZone) -> bool:
        """Whether the zone's rules admit this credential."""

    @abstractmethod
    def allowed_until(self, entry_time: datetime) -> datetime:
        """When a stay that starts at `entry_time` becomes an overstay."""

    @abstractmethod
    def record_entry(self) -> None:
        """Update the credential after it was used to enter."""

    @abstractmethod
    def record_exit(self) -> None:
        """Update the credential after the vehicle left."""
