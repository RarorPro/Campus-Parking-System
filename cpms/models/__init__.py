"""Model layer: domain classes and business rules. It knows nothing about SQL or HTTP."""
from .credential import AccessCredential, next_closing_time
from .enums import (
    AccessResult,
    Channel,
    CredentialType,
    FineStatus,
    GateDirection,
    PassStatus,
    PaymentStatus,
    Permission,
    PermitStatus,
    PermitType,
    SessionStatus,
    SuspensionCause,
    UserRole,
    ViolationType,
)
from .fine import Fine, Payment
from .gate import Gate
from .permit import ParkingPermit
from .plate import normalize_plate
from .records import AccessDecision, AuditLogEntry, Delivery, GateEvent, Notification
from .session import ParkingSession
from .users import (
    ParkingAdministrator,
    SecurityOfficer,
    StaffMember,
    Student,
    UniversityMember,
    User,
    create_user,
)
from .vehicle import Vehicle
from .violation import Violation
from .visitor import Visitor, VisitorPass
from .zone import ParkingZone

__all__ = [
    "AccessCredential", "AccessDecision", "AccessResult", "AuditLogEntry", "Channel",
    "CredentialType", "Delivery", "Fine", "FineStatus", "Gate", "GateDirection", "GateEvent",
    "Notification", "ParkingAdministrator", "ParkingPermit", "ParkingSession", "ParkingZone",
    "PassStatus", "Payment", "PaymentStatus", "Permission", "PermitStatus", "PermitType",
    "SecurityOfficer", "SessionStatus", "StaffMember", "Student", "SuspensionCause",
    "UniversityMember", "User", "UserRole", "Vehicle", "Violation", "ViolationType", "Visitor",
    "VisitorPass", "create_user", "next_closing_time", "normalize_plate",
]
