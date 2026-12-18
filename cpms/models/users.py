"""User hierarchy (Section 11): each role defines its own behaviour."""
import re
from abc import ABC, abstractmethod
from datetime import date

from ..errors import ValidationError
from .common import add_one_year, new_id, require_text, semester_end
from .enums import Permission, PermitType, UserRole
from .fine import Fine
from .vehicle import Vehicle

_EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE_PATTERN = re.compile(r"\+?[0-9 \-]{8,20}")


class User(ABC):
    """Anyone who can log in. Passwords stay in the university directory."""

    def __init__(
        self,
        name: str,
        email: str,
        phone: str = "",
        *,
        contact_email: str | None = None,
        user_id: str | None = None,
    ) -> None:
        self._user_id = user_id or new_id("USR")
        self._name = require_text(name, "Name", 100)
        self._email = email.strip().lower()
        self._phone = phone
        self._contact_email = contact_email or self._email

    @property
    def user_id(self) -> str:
        return self._user_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def email(self) -> str:
        """University e-mail used to log in; owned by SIS/HR (CON2)."""
        return self._email

    @property
    def phone(self) -> str:
        return self._phone

    @property
    def contact_email(self) -> str:
        """Where notifications are sent; the user can change it (A4)."""
        return self._contact_email

    @property
    @abstractmethod
    def role(self) -> UserRole:
        """The role shown in the interface and stored with the account."""

    @property
    @abstractmethod
    def permissions(self) -> frozenset[Permission]:
        """What this kind of user may do (RBAC, FR1)."""

    def has_permission(self, permission: Permission) -> bool:
        return permission in self.permissions

    def update_contact(self, contact_email: str, phone: str) -> None:
        contact_email, phone = contact_email.strip(), phone.strip()
        if len(contact_email) > 200 or not _EMAIL_PATTERN.fullmatch(contact_email):
            raise ValidationError("Enter a valid e-mail address.")
        if phone and not _PHONE_PATTERN.fullmatch(phone):
            raise ValidationError("Enter a valid phone number.")
        self._contact_email = contact_email
        self._phone = phone


class UniversityMember(User):
    """Student or staff member: owns vehicles, hosts visitors, pays fines."""

    MAX_ACTIVE_VEHICLES = 2

    def __init__(
        self,
        name: str,
        email: str,
        university_id: str,
        phone: str = "",
        *,
        contact_email: str | None = None,
        user_id: str | None = None,
        vehicles: list[Vehicle] | None = None,
        fines: list[Fine] | None = None,
    ) -> None:
        super().__init__(name, email, phone, contact_email=contact_email, user_id=user_id)
        self._university_id = university_id
        self._vehicles = list(vehicles or [])
        self._fines = list(fines or [])

    @property
    def university_id(self) -> str:
        return self._university_id

    @property
    def permissions(self) -> frozenset[Permission]:
        return frozenset({Permission.USE_MEMBER_SERVICES})

    def get_vehicles(self) -> list[Vehicle]:
        """The member's active vehicles."""
        return [vehicle for vehicle in self._vehicles if vehicle.is_active]

    def has_outstanding_fines(self, today: date) -> bool:
        """True while any fine is overdue; this blocks permits (BR4)."""
        return any(fine.is_overdue(today) for fine in self._fines)

    def can_register_vehicle(self) -> bool:
        return len(self.get_vehicles()) < self.MAX_ACTIVE_VEHICLES

    @abstractmethod
    def get_eligible_permit_type(self) -> PermitType:
        """The permit type this kind of member receives (FR3)."""

    @abstractmethod
    def calculate_permit_expiry(self, start: date) -> date:
        """Last valid day of a permit that starts on `start` (BR5)."""


class Student(UniversityMember):
    """Receives semester permits."""

    @property
    def role(self) -> UserRole:
        return UserRole.STUDENT

    def get_eligible_permit_type(self) -> PermitType:
        return PermitType.STUDENT_SEMESTER

    def calculate_permit_expiry(self, start: date) -> date:
        return semester_end(start)


class StaffMember(UniversityMember):
    """Receives annual permits."""

    @property
    def role(self) -> UserRole:
        return UserRole.STAFF

    def get_eligible_permit_type(self) -> PermitType:
        return PermitType.STAFF_ANNUAL

    def calculate_permit_expiry(self, start: date) -> date:
        return add_one_year(start)


class SecurityOfficer(User):
    """Supervises gates and records violations."""

    @property
    def role(self) -> UserRole:
        return UserRole.SECURITY_OFFICER

    @property
    def permissions(self) -> frozenset[Permission]:
        return frozenset(
            {
                Permission.OPERATE_GATES,
                Permission.REGISTER_WALK_IN,
                Permission.RECORD_VIOLATION,
            }
        )


class ParkingAdministrator(User):
    """Reviews permits and appeals, configures zones, reads reports and the audit log."""

    @property
    def role(self) -> UserRole:
        return UserRole.ADMIN

    @property
    def permissions(self) -> frozenset[Permission]:
        return frozenset(
            {
                Permission.RECORD_VIOLATION,
                Permission.REVIEW_PERMITS,
                Permission.DECIDE_APPEALS,
                Permission.CONFIGURE_PARKING,
                Permission.VIEW_REPORTS,
                Permission.VIEW_AUDIT_LOG,
            }
        )


_USER_CLASSES: dict[UserRole, type[User]] = {
    UserRole.STUDENT: Student,
    UserRole.STAFF: StaffMember,
    UserRole.SECURITY_OFFICER: SecurityOfficer,
    UserRole.ADMIN: ParkingAdministrator,
}


def create_user(role: UserRole, *, university_id: str | None = None, **details) -> User:
    """Factory: build the class that matches the role.

    `university_id` is kept only for members, the people SIS/HR is asked about.
    """
    user_class = _USER_CLASSES[role]
    if issubclass(user_class, UniversityMember):
        details["university_id"] = university_id
    return user_class(**details)
