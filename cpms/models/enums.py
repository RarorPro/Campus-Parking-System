"""Value types used by the domain classes (Section 11 enumerations)."""
from enum import Enum


class LabelledEnum(str, Enum):
    """String enum with a human-readable label, e.g. UNDER_APPEAL -> 'Under appeal'."""

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").capitalize()


class UserRole(LabelledEnum):
    STUDENT = "STUDENT"
    STAFF = "STAFF"
    SECURITY_OFFICER = "SECURITY_OFFICER"
    ADMIN = "ADMIN"


class Permission(LabelledEnum):
    """What a user may do. Each role is granted a set of these (RBAC, FR1)."""

    USE_MEMBER_SERVICES = "USE_MEMBER_SERVICES"
    OPERATE_GATES = "OPERATE_GATES"
    REGISTER_WALK_IN = "REGISTER_WALK_IN"
    RECORD_VIOLATION = "RECORD_VIOLATION"
    REVIEW_PERMITS = "REVIEW_PERMITS"
    DECIDE_APPEALS = "DECIDE_APPEALS"
    CONFIGURE_PARKING = "CONFIGURE_PARKING"
    VIEW_REPORTS = "VIEW_REPORTS"
    VIEW_AUDIT_LOG = "VIEW_AUDIT_LOG"


class PermitType(LabelledEnum):
    STUDENT_SEMESTER = "STUDENT_SEMESTER"
    STAFF_ANNUAL = "STAFF_ANNUAL"


class PermitStatus(LabelledEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"
    SUSPENDED = "SUSPENDED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class SuspensionCause(LabelledEnum):
    """Why a permit is suspended; only OVERDUE_FINE is lifted by a payment."""

    ADMINISTRATOR = "ADMINISTRATOR"
    OVERDUE_FINE = "OVERDUE_FINE"


class SessionStatus(LabelledEnum):
    ACTIVE = "ACTIVE"
    OVERSTAYED = "OVERSTAYED"
    CLOSED = "CLOSED"


class PassStatus(LabelledEnum):
    ISSUED = "ISSUED"
    ENTERED = "ENTERED"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class ViolationType(LabelledEnum):
    NO_VALID_PERMIT = "NO_VALID_PERMIT"
    WRONG_ZONE = "WRONG_ZONE"
    DOUBLE_PARKING = "DOUBLE_PARKING"
    OVERSTAY = "OVERSTAY"


class FineStatus(LabelledEnum):
    UNPAID = "UNPAID"
    UNDER_APPEAL = "UNDER_APPEAL"
    PAID = "PAID"
    OVERDUE = "OVERDUE"
    WAIVED = "WAIVED"


class PaymentStatus(LabelledEnum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class GateDirection(LabelledEnum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"


class CredentialType(LabelledEnum):
    QR_CODE = "QR_CODE"
    LICENSE_PLATE = "LICENSE_PLATE"


class AccessResult(LabelledEnum):
    GRANTED = "GRANTED"
    DENIED = "DENIED"
    REDIRECTED = "REDIRECTED"


class Channel(LabelledEnum):
    EMAIL = "EMAIL"
    SMS = "SMS"
    IN_APP = "IN_APP"
