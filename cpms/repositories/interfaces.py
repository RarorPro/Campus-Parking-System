"""Persistence contracts used by the controllers.

The Phase 2 design had one ParkingRepository with every query. It is split here
into one small interface per aggregate (ISP), and the controllers depend on
these abstractions instead of on SQLite (DIP).
"""
from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from datetime import date, datetime

from ..models import (
    AuditLogEntry,
    Delivery,
    Fine,
    FineStatus,
    Gate,
    GateEvent,
    Notification,
    ParkingPermit,
    ParkingSession,
    ParkingZone,
    Payment,
    PermitStatus,
    UniversityMember,
    User,
    UserRole,
    Vehicle,
    Violation,
    ViolationType,
    VisitorPass,
)


class IUnitOfWork(ABC):
    @abstractmethod
    def transaction(self) -> AbstractContextManager[None]:
        """Run a block atomically: everything in it is saved, or nothing is."""


class IUserRepository(ABC):
    @abstractmethod
    def find_by_id(self, user_id: str) -> User | None: ...

    @abstractmethod
    def find_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    def find_member_by_university_id(self, university_id: str) -> UniversityMember | None: ...

    @abstractmethod
    def find_by_role(self, role: UserRole) -> list[User]: ...

    @abstractmethod
    def save(self, user: User) -> None: ...


class IVehicleRepository(ABC):
    @abstractmethod
    def find_by_id(self, vehicle_id: str) -> Vehicle | None: ...

    @abstractmethod
    def find_active_by_plate(self, plate_number: str) -> Vehicle | None: ...

    @abstractmethod
    def save(self, vehicle: Vehicle) -> None: ...


class IPermitRepository(ABC):
    @abstractmethod
    def find_by_id(self, permit_id: str) -> ParkingPermit | None: ...

    @abstractmethod
    def find_by_qr(self, qr_code: str) -> ParkingPermit | None: ...

    @abstractmethod
    def find_by_status(self, *statuses: PermitStatus) -> list[ParkingPermit]: ...

    @abstractmethod
    def find_by_member(self, member_id: str) -> list[ParkingPermit]: ...

    @abstractmethod
    def save(self, permit: ParkingPermit) -> None: ...


class IVisitorPassRepository(ABC):
    @abstractmethod
    def find_by_id(self, pass_id: str) -> VisitorPass | None: ...

    @abstractmethod
    def find_by_qr(self, qr_code: str) -> VisitorPass | None: ...

    @abstractmethod
    def find_by_plate_and_date(self, plate_number: str, visit_date: date) -> VisitorPass | None:
        """The newest pass of that plate for the date, ignoring cancelled ones."""

    @abstractmethod
    def find_by_host(self, host_id: str) -> list[VisitorPass]: ...

    @abstractmethod
    def count_for_host(self, host_id: str, visit_date: date) -> int:
        """Passes of the host for the date, ignoring cancelled ones (BR7)."""

    @abstractmethod
    def find_unused_before(self, day: date) -> list[VisitorPass]: ...

    @abstractmethod
    def save(self, visitor_pass: VisitorPass) -> None: ...


class IZoneRepository(ABC):
    @abstractmethod
    def find_by_id(self, zone_id: str) -> ParkingZone | None: ...

    @abstractmethod
    def find_by_name(self, name: str) -> ParkingZone | None: ...

    @abstractmethod
    def find_all(self) -> list[ParkingZone]: ...

    @abstractmethod
    def save(self, zone: ParkingZone) -> None: ...


class IGateRepository(ABC):
    @abstractmethod
    def find_by_id(self, gate_id: str) -> Gate | None: ...

    @abstractmethod
    def find_all(self) -> list[Gate]: ...

    @abstractmethod
    def save(self, gate: Gate) -> None: ...


class ISessionRepository(ABC):
    @abstractmethod
    def find_by_id(self, session_id: str) -> ParkingSession | None: ...

    @abstractmethod
    def find_open_by_plate(self, plate_number: str) -> ParkingSession | None: ...

    @abstractmethod
    def find_open(self) -> list[ParkingSession]: ...

    @abstractmethod
    def find_overlapping(self, start: datetime, end: datetime) -> list[ParkingSession]:
        """Sessions during which a vehicle was parked at some point in [start, end)."""

    @abstractmethod
    def save(self, session: ParkingSession) -> None: ...


class IGateEventRepository(ABC):
    @abstractmethod
    def add(self, event: GateEvent) -> None: ...

    @abstractmethod
    def find_recent(self, limit: int) -> list[GateEvent]: ...

    @abstractmethod
    def find_between(self, start: datetime, end: datetime) -> list[GateEvent]: ...


class IViolationRepository(ABC):
    @abstractmethod
    def find_by_id(self, violation_id: str) -> Violation | None: ...

    @abstractmethod
    def find_recent(self, limit: int) -> list[Violation]: ...

    @abstractmethod
    def find_between(self, start: datetime, end: datetime) -> list[Violation]: ...

    @abstractmethod
    def exists_since(
        self, plate_number: str, violation_type: ViolationType, since: datetime
    ) -> bool: ...

    @abstractmethod
    def save(self, violation: Violation) -> None: ...


class IFineRepository(ABC):
    @abstractmethod
    def find_by_id(self, fine_id: str) -> Fine | None: ...

    @abstractmethod
    def find_by_violation(self, violation_id: str) -> Fine | None: ...

    @abstractmethod
    def find_by_member(self, member_id: str) -> list[Fine]: ...

    @abstractmethod
    def find_by_status(self, status: FineStatus) -> list[Fine]: ...

    @abstractmethod
    def save(self, fine: Fine) -> None: ...


class IPaymentRepository(ABC):
    @abstractmethod
    def find_by_fine(self, fine_id: str) -> list[Payment]: ...

    @abstractmethod
    def save(self, payment: Payment) -> None: ...


class IFineScheduleRepository(ABC):
    @abstractmethod
    def get_amount(self, violation_type: ViolationType) -> float: ...

    @abstractmethod
    def get_all(self) -> dict[ViolationType, float]: ...

    @abstractmethod
    def set_amount(self, violation_type: ViolationType, amount: float) -> None: ...


class INotificationRepository(ABC):
    @abstractmethod
    def add(self, notification: Notification) -> None: ...

    @abstractmethod
    def find_by_user(self, user_id: str, limit: int) -> list[Notification]: ...

    @abstractmethod
    def count_unread(self, user_id: str) -> int: ...

    @abstractmethod
    def mark_all_read(self, user_id: str) -> None: ...


class IDeliveryRepository(ABC):
    @abstractmethod
    def save(self, delivery: Delivery) -> None: ...

    @abstractmethod
    def find_recent(self, limit: int) -> list[Delivery]: ...

    @abstractmethod
    def find_undelivered(self) -> list[Delivery]: ...


class IAuditLogRepository(ABC):
    """Append-only on purpose: there is no update and no delete (NFR5)."""

    @abstractmethod
    def append(self, entry: AuditLogEntry) -> None: ...

    @abstractmethod
    def find_last(self) -> AuditLogEntry | None: ...

    @abstractmethod
    def find_all(self) -> list[AuditLogEntry]:
        """Every entry, oldest first."""


class ISettingsRepository(ABC):
    @abstractmethod
    def get(self, name: str, default: str) -> str: ...

    @abstractmethod
    def set(self, name: str, value: str) -> None: ...
