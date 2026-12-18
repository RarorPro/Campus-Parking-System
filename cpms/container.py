"""Composition root: the one place that chooses concrete classes (DIP).

Everything else receives its collaborators through the constructor and knows
only their interfaces. Connecting a real payment gateway, SIS/HR system or
database means changing this file and nothing in the controllers.
"""
from collections.abc import Callable
from pathlib import Path

from .controllers.administration import AdministrationController
from .controllers.auth import AuthController
from .controllers.enforcement import EnforcementController
from .controllers.gate_access import GateAccessController
from .controllers.maintenance import MaintenanceController
from .controllers.registration import RegistrationController
from .controllers.reporting import ReportController
from .controllers.visitors import VisitorController
from .models import CredentialType
from .repositories.database import Database
from .repositories.enforcement import (
    SqliteFineRepository,
    SqliteFineScheduleRepository,
    SqlitePaymentRepository,
    SqliteViolationRepository,
)
from .repositories.parking import (
    SqliteGateEventRepository,
    SqliteGateRepository,
    SqliteSessionRepository,
    SqliteZoneRepository,
)
from .repositories.people import (
    SqlitePermitRepository,
    SqliteUserRepository,
    SqliteVehicleRepository,
    SqliteVisitorPassRepository,
)
from .repositories.system import (
    SqliteAuditLogRepository,
    SqliteDeliveryRepository,
    SqliteNotificationRepository,
    SqliteSettingsRepository,
)
from .services.clock import DemoClock, SystemClock
from .services.credentials import CredentialStore, LicensePlateResolver, QrCodeResolver
from .services.external import (
    JsonUniversityDirectory,
    SandboxPaymentGateway,
    SimulatedNotificationService,
)
from .services.interfaces import (
    Clock,
    INotificationService,
    IPaymentGateway,
    IUniversityDirectory,
)
from .services.permit_standing import PermitStandingPolicy
from .services.reports import OccupancyReport, PermitReport, ViolationReport
from .services.support import AccessPolicy, AuditTrail, Notifier

DIRECTORY_FILE = Path(__file__).parent / "data" / "university_directory.json"


class Container:
    """Builds the controllers. Tests replace the external systems and the clock."""

    def __init__(
        self,
        database_path: str | Path,
        *,
        clock: Clock | None = None,
        is_demo: bool = False,
        directory: IUniversityDirectory | None = None,
        gateway: IPaymentGateway | None = None,
        notification_service: INotificationService | None = None,
        build_pass_link: Callable[[str], str] = lambda qr_code: f"/pass/{qr_code}",
    ) -> None:
        self.database = database = Database(database_path)
        self.directory = directory or JsonUniversityDirectory(DIRECTORY_FILE)

        # Repositories
        self.permits = SqlitePermitRepository(database)
        self.vehicles = SqliteVehicleRepository(database, self.permits)
        self.fines = SqliteFineRepository(database)
        self.users = SqliteUserRepository(database, self.vehicles, self.fines)
        self.passes = SqliteVisitorPassRepository(database)
        self.zones = SqliteZoneRepository(database)
        self.gate_repository = SqliteGateRepository(database)
        self.sessions = SqliteSessionRepository(database)
        self.events = SqliteGateEventRepository(database)
        self.violations = SqliteViolationRepository(database)
        self.payments = SqlitePaymentRepository(database)
        self.schedule = SqliteFineScheduleRepository(database)
        settings = SqliteSettingsRepository(database)

        # Services
        clock = clock or SystemClock()
        self.clock = clock = DemoClock(clock, settings) if is_demo else clock
        access = AccessPolicy(self.users)
        self.audit = audit = AuditTrail(SqliteAuditLogRepository(database), database, clock)
        self.notifier = notifier = Notifier(
            SqliteNotificationRepository(database),
            SqliteDeliveryRepository(database),
            self.users,
            notification_service or SimulatedNotificationService(),
            clock,
        )

        # Controllers
        self.auth = AuthController(self.directory, self.users, notifier, audit, database)
        self.registration = RegistrationController(
            self.users, self.vehicles, self.permits, self.sessions, self.directory,
            access, notifier, audit, database, clock,
        )
        self.visitors = VisitorController(
            self.users, self.passes, access, notifier, audit, database, clock, build_pass_link
        )
        self.enforcement = EnforcementController(
            self.users, self.vehicles, self.passes, self.sessions, self.violations, self.fines,
            self.payments, self.schedule, gateway or SandboxPaymentGateway(),
            PermitStandingPolicy(self.permits, self.users, notifier, clock),
            access, notifier, audit, database, clock,
        )
        self.gates = GateAccessController(
            self.gate_repository, self.zones, self.sessions, self.events,
            CredentialStore(self.permits, self.passes),
            {
                CredentialType.QR_CODE: QrCodeResolver(self.permits, self.passes),
                CredentialType.LICENSE_PLATE: LicensePlateResolver(self.vehicles, self.passes),
            },
            self.enforcement, access, notifier, audit, database, clock,
        )
        self.administration = AdministrationController(
            self.zones, self.gate_repository, self.schedule, access, notifier, audit, database
        )
        self.reports = ReportController(
            [
                OccupancyReport(self.zones, self.sessions, self.events),
                PermitReport(self.permits),
                ViolationReport(self.violations, self.fines),
            ],
            access,
        )
        self.maintenance = MaintenanceController(
            self.registration, self.visitors, self.gates, self.enforcement,
            settings, access, notifier, audit, database, clock,
        )
