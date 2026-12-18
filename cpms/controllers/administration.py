"""AdministrationController: zones, fine schedule, audit log and outbox (FR13, FR14)."""
from collections.abc import Set
from math import isfinite

from ..errors import BusinessRuleError, ConfirmationRequiredError, NotFoundError, ValidationError
from ..models import (
    AuditLogEntry,
    Delivery,
    Gate,
    GateDirection,
    ParkingZone,
    Permission,
    PermitType,
    ViolationType,
)
from ..repositories.interfaces import (
    IFineScheduleRepository,
    IGateRepository,
    IUnitOfWork,
    IZoneRepository,
)
from ..services.support import AccessPolicy, AuditTrail, Notifier


class AdministrationController:
    MAX_FINE_AMOUNT = 100_000

    def __init__(
        self,
        zones: IZoneRepository,
        gates: IGateRepository,
        schedule: IFineScheduleRepository,
        access: AccessPolicy,
        notifier: Notifier,
        audit: AuditTrail,
        work: IUnitOfWork,
    ) -> None:
        self._zones = zones
        self._gates = gates
        self._schedule = schedule
        self._access = access
        self._notifier = notifier
        self._audit = audit
        self._work = work

    # --- zones -----------------------------------------------------------

    def list_zones(self, admin_id: str) -> list[ParkingZone]:
        self._access.authorize(admin_id, Permission.CONFIGURE_PARKING)
        return self._zones.find_all()

    def get_zone(self, admin_id: str, zone_id: str) -> ParkingZone:
        self._access.authorize(admin_id, Permission.CONFIGURE_PARKING)
        zone = self._zones.find_by_id(zone_id)
        if zone is None:
            raise NotFoundError("Zone not found.")
        return zone

    def create_zone(
        self,
        admin_id: str,
        name: str,
        capacity: int,
        allowed_permit_types: Set[PermitType],
        is_visitor_zone: bool,
        position: tuple[float, float],
    ) -> ParkingZone:
        """Create a zone with one entry gate and one exit gate."""
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.CONFIGURE_PARKING)
            zone = ParkingZone(name, capacity, allowed_permit_types, is_visitor_zone, position)
            self._require_unique_name(zone)
            self._zones.save(zone)
            for direction in GateDirection:
                location = f"{zone.name} - {direction.label}"
                self._gates.save(Gate(zone.zone_id, location, direction))
            self._audit.record("ZONE_CREATED", admin.email, self._summarize(zone))
            return zone

    def update_zone(
        self,
        admin_id: str,
        zone_id: str,
        name: str,
        capacity: int,
        allowed_permit_types: Set[PermitType],
        is_visitor_zone: bool,
        position: tuple[float, float],
        is_confirmed: bool = False,
    ) -> None:
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.CONFIGURE_PARKING)
            zone = self.get_zone(admin_id, zone_id)
            before = self._summarize(zone)
            zone.configure(name, capacity, allowed_permit_types, is_visitor_zone, position)
            self._require_unique_name(zone)
            if capacity < zone.occupied_count and not is_confirmed:
                raise ConfirmationRequiredError(
                    f"{zone.occupied_count} vehicles are parked in {zone.name}, more than the new "
                    f"capacity of {capacity}. New entries will be redirected until it empties."
                )
            self._zones.save(zone)
            self._audit.record(
                "ZONE_UPDATED", admin.email, f"{before} -> {self._summarize(zone)}"
            )

    # --- fine schedule ---------------------------------------------------

    def get_fine_schedule(self, admin_id: str) -> dict[ViolationType, float]:
        self._access.authorize(admin_id, Permission.CONFIGURE_PARKING)
        return self._schedule.get_all()

    def update_fine_schedule(self, admin_id: str, amounts: dict[ViolationType, float]) -> None:
        with self._work.transaction():
            admin = self._access.authorize(admin_id, Permission.CONFIGURE_PARKING)
            current = self._schedule.get_all()
            for violation_type, amount in amounts.items():
                if not isfinite(amount) or not 0 < amount <= self.MAX_FINE_AMOUNT:
                    raise ValidationError(
                        f"{violation_type.label}: enter an amount between 1 and "
                        f"{self.MAX_FINE_AMOUNT} EGP."
                    )
                if amount != current[violation_type]:
                    self._schedule.set_amount(violation_type, amount)
                    self._audit.record(
                        "FINE_SCHEDULE_UPDATED",
                        admin.email,
                        f"{violation_type.value}: {current[violation_type]:.2f} -> "
                        f"{amount:.2f} EGP",
                    )

    # --- oversight -------------------------------------------------------

    def get_audit_log(self, admin_id: str) -> tuple[list[AuditLogEntry], bool]:
        """Every audit entry, newest first, and whether the chain is intact."""
        self._access.authorize(admin_id, Permission.VIEW_AUDIT_LOG)
        return self._audit.get_entries(), self._audit.is_intact()

    def get_outbox(self, admin_id: str) -> list[Delivery]:
        self._access.authorize(admin_id, Permission.VIEW_AUDIT_LOG)
        return self._notifier.get_outbox()

    # --- internals -------------------------------------------------------

    def _require_unique_name(self, zone: ParkingZone) -> None:
        existing = self._zones.find_by_name(zone.name)
        if existing and existing.zone_id != zone.zone_id:
            raise BusinessRuleError(f"A zone named {zone.name} already exists.")

    @staticmethod
    def _summarize(zone: ParkingZone) -> str:
        types = sorted(t.value for t in zone.allowed_permit_types)
        if zone.is_visitor_zone:
            types.append("VISITORS")
        return f"{zone.name} (capacity {zone.capacity}, accepts {', '.join(types)})"
