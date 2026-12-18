"""Contracts of the external systems (Section 3) and of the collaborating services."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime

from ..models import Channel, ParkingSession, UserRole


@dataclass(frozen=True)
class DirectoryRecord:
    """What SIS/HR tells CPMS about a person. CPMS only reads it (CON2)."""

    name: str
    email: str
    role: UserRole
    phone: str
    university_id: str


class IAuthenticator(ABC):
    """Login side of the university directory."""

    @abstractmethod
    def authenticate(self, email: str, password: str) -> DirectoryRecord | None:
        """Return the person's record, or None if the credentials are wrong."""


class IMembershipDirectory(ABC):
    """Enrolment/employment side of the university directory."""

    @abstractmethod
    def verify_member(self, university_id: str) -> bool:
        """Whether the person is currently enrolled or employed.

        Raises ExternalServiceError if SIS/HR cannot be reached.
        """


class IUniversityDirectory(IAuthenticator, IMembershipDirectory):
    """The whole SIS/HR system. Each controller asks only for the half it needs (ISP)."""


class INotificationService(ABC):
    @abstractmethod
    def send(self, recipient: str, channel: Channel, message: str) -> bool:
        """Deliver an e-mail or SMS; False means it should be retried later."""


class IPaymentGateway(ABC):
    @abstractmethod
    def charge(self, amount: float, reference: str, card_token: str) -> str:
        """Charge the card behind the token and return the transaction reference.

        Raises PaymentDeclinedError or ExternalServiceError.
        """


class IOverstayRecorder(ABC):
    """What the gate needs from enforcement, and nothing more (ISP)."""

    @abstractmethod
    def record_overstay(self, session: ParkingSession, location: str) -> None:
        """Record an OVERSTAY violation for a session that ended too late."""


class Clock(ABC):
    """Source of the current time, so that tests and demos can control it."""

    @abstractmethod
    def now(self) -> datetime: ...

    def today(self) -> date:
        return self.now().date()
