"""Shared fixtures: a controllable clock, fake external systems and a small campus."""
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest

from cpms.app import create_app
from cpms.container import Container
from cpms.errors import ExternalServiceError
from cpms.models import (
    AccessDecision,
    CredentialType,
    Fine,
    Gate,
    GateDirection,
    ParkingPermit,
    ParkingZone,
    PermitType,
    UserRole,
    ViolationType,
)
from cpms.services.interfaces import (
    Clock,
    DirectoryRecord,
    INotificationService,
    IUniversityDirectory,
)

PASSWORD = "correct-password"
GATE_KEY = "test-gate-key"


class FixedClock(Clock):
    """Stands still until a test moves it. Starts on a Sunday, a working day."""

    def __init__(self) -> None:
        self.current = datetime(2026, 10, 4, 9, 0)

    def now(self) -> datetime:
        return self.current

    def advance(self, **delta) -> None:
        self.current += timedelta(**delta)


class FakeDirectory(IUniversityDirectory):
    """SIS/HR stub whose answers the tests can change."""

    def __init__(self) -> None:
        self.records: list[DirectoryRecord] = []
        self.inactive: set[str] = set()
        self.is_down = False

    def authenticate(self, email: str, password: str) -> DirectoryRecord | None:
        if password != PASSWORD:
            return None
        return next((record for record in self.records if record.email == email), None)

    def verify_member(self, university_id: str) -> bool:
        if self.is_down:
            raise ExternalServiceError("SIS/HR is unavailable. Try again later.")
        return university_id not in self.inactive


class RecordingNotificationService(INotificationService):
    def __init__(self) -> None:
        self.is_down = False
        self.sent: list[tuple[str, str]] = []

    def send(self, recipient, channel, message) -> bool:
        if self.is_down:
            return False
        self.sent.append((recipient, message))
        return True


class Campus:
    """Four zones, five users and shortcuts for the steps that tests repeat."""

    def __init__(self) -> None:
        self.clock = FixedClock()
        self.directory = FakeDirectory()
        self.messages = RecordingNotificationService()
        self.cpms = Container(
            ":memory:",
            clock=self.clock,
            directory=self.directory,
            notification_service=self.messages,
        )
        self.student = self._add_user("student", UserRole.STUDENT)
        self.other_student = self._add_user("other", UserRole.STUDENT)
        self.staff = self._add_user("staff", UserRole.STAFF)
        self.officer = self._add_user("officer", UserRole.SECURITY_OFFICER)
        self.admin = self._add_user("admin", UserRole.ADMIN)

        self.gates: dict[tuple[str, GateDirection], str] = {}
        self.zone_ids: dict[str, str] = {}
        self.add_zone("A", 100, {PermitType.STUDENT_SEMESTER}, position=(0, 0))
        self.add_zone("B", 10, set(PermitType), position=(100, 0))
        self.add_zone("C", 50, {PermitType.STAFF_ANNUAL}, position=(50, 0))
        self.add_zone("V", 20, set(), is_visitor_zone=True, position=(300, 0))
        self.cpms.schedule.set_amount(ViolationType.WRONG_ZONE, 200)

    def _add_user(self, name: str, role: UserRole) -> str:
        record = DirectoryRecord(
            name.title(), f"{name}@uni.example", role, "01000000000", f"ID-{name}"
        )
        self.directory.records.append(record)
        return self.cpms.auth.get_or_create_user(record).user_id

    def add_zone(self, name: str, capacity: int, types: set, **options) -> None:
        zone = ParkingZone(f"Zone {name}", capacity, types, **options)
        self.cpms.zones.save(zone)
        self.zone_ids[name] = zone.zone_id
        for direction in GateDirection:
            gate = Gate(zone.zone_id, f"{name} {direction.value}", direction)
            self.cpms.gate_repository.save(gate)
            self.gates[name, direction] = gate.gate_id

    def zone(self, name: str) -> ParkingZone:
        return self.cpms.zones.find_by_id(self.zone_ids[name])

    def set_occupancy(self, name: str, occupied: int) -> None:
        zone = self.zone(name)
        self.cpms.zones.save(
            ParkingZone(
                zone.name,
                zone.capacity,
                zone.allowed_permit_types,
                zone.is_visitor_zone,
                zone.position,
                zone_id=zone.zone_id,
                occupied_count=occupied,
            )
        )

    def register(self, plate: str, member: str | None = None):
        return self.cpms.registration.register_vehicle(
            member or self.student, plate, "Hyundai", "Elantra", "White"
        )

    def apply(self, plate: str = "ABC 1234", member: str | None = None) -> ParkingPermit:
        member = member or self.student
        vehicle = self.register(plate, member)
        return self.cpms.registration.apply_for_permit(member, vehicle.vehicle_id)

    def issue_permit(self, plate: str = "ABC 1234", member: str | None = None) -> ParkingPermit:
        permit = self.apply(plate, member)
        return self.cpms.registration.review_application(permit.permit_id, self.admin, True)

    def permit(self, permit: ParkingPermit) -> ParkingPermit:
        """The stored, current state of the permit."""
        return self.cpms.permits.find_by_id(permit.permit_id)

    def enter(
        self, zone: str, credential: str, kind: CredentialType = CredentialType.LICENSE_PLATE
    ) -> AccessDecision:
        gate = self.gates[zone, GateDirection.ENTRY]
        return self.cpms.gates.process_entry(gate, credential, kind)

    def leave(
        self, zone: str, credential: str, kind: CredentialType = CredentialType.LICENSE_PLATE
    ) -> AccessDecision:
        gate = self.gates[zone, GateDirection.EXIT]
        return self.cpms.gates.process_exit(gate, credential, kind)

    def fine(self, plate: str = "ABC 1234", kind=ViolationType.WRONG_ZONE) -> Fine:
        violation = self.cpms.enforcement.record_violation(self.officer, plate, kind, "Zone C")
        return self.cpms.fines.find_by_violation(violation.violation_id)

    def stored_fine(self, fine: Fine) -> Fine:
        return self.cpms.fines.find_by_id(fine.fine_id)

    def inbox(self, user_id: str) -> list[str]:
        return [item.message for item in self.cpms.notifier.get_inbox(user_id)]

    def audit_actions(self) -> list[str]:
        return [entry.action for entry in self.cpms.audit.get_entries()]


@pytest.fixture
def campus() -> Iterator[Campus]:
    campus = Campus()
    yield campus
    campus.cpms.database.close()


class Browser:
    """Flask test client that fills in the CSRF token like the real forms do."""

    def __init__(self, app) -> None:
        self.client = app.test_client()

    def get(self, url: str, **options):
        return self.client.get(url, **options)

    def post(self, url: str, data: dict | None = None, **options):
        self.client.get("/login")
        with self.client.session_transaction() as session:
            token = session.setdefault("csrf_token", "test-token")
        options.setdefault("follow_redirects", True)
        return self.client.post(url, data={"csrf_token": token, **(data or {})}, **options)

    def login(self, name: str, password: str = PASSWORD):
        return self.post("/login", {"email": f"{name}@uni.example", "password": password})


@pytest.fixture
def app(campus, tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "GATE_API_KEY": GATE_KEY,
            "UPLOAD_FOLDER": tmp_path,
            "DEMO_MODE": False,
        },
        campus.cpms,
    )


@pytest.fixture
def browser(app) -> Browser:
    return Browser(app)
