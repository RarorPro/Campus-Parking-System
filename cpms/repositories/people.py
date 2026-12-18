"""SQLite repositories for users, vehicles, permits and visitor passes."""
from datetime import date
from sqlite3 import Row

from ..models import (
    ParkingPermit,
    PassStatus,
    PermitStatus,
    PermitType,
    SuspensionCause,
    UniversityMember,
    User,
    UserRole,
    Vehicle,
    Visitor,
    VisitorPass,
    create_user,
)
from .database import Database, SqliteRepository, to_date
from .interfaces import (
    IFineRepository,
    IPermitRepository,
    IUserRepository,
    IVehicleRepository,
    IVisitorPassRepository,
)


class SqlitePermitRepository(SqliteRepository, IPermitRepository):
    table = "permits"
    source = "permit_details"  # a view that adds the plate and owner of the vehicle
    key = "permit_id"

    def find_by_id(self, permit_id: str) -> ParkingPermit | None:
        return self._first("WHERE permit_id = ?", permit_id)

    def find_by_qr(self, qr_code: str) -> ParkingPermit | None:
        return self._first("WHERE qr_code = ?", qr_code)

    def find_by_status(self, *statuses: PermitStatus) -> list[ParkingPermit]:
        marks = ", ".join("?" for _ in statuses)
        rows = self._select(
            f"WHERE status IN ({marks}) ORDER BY sequence", *statuses
        )
        return [self._to_permit(row) for row in rows]

    def find_by_member(self, member_id: str) -> list[ParkingPermit]:
        rows = self._select("WHERE owner_id = ? ORDER BY sequence DESC", member_id)
        return [self._to_permit(row) for row in rows]

    def find_by_vehicle(self, vehicle_id: str) -> list[ParkingPermit]:
        rows = self._select("WHERE vehicle_id = ? ORDER BY sequence DESC", vehicle_id)
        return [self._to_permit(row) for row in rows]

    def save(self, permit: ParkingPermit) -> None:
        self._upsert(
            permit_id=permit.permit_id,
            vehicle_id=permit.vehicle_id,
            type=permit.type,
            status=permit.status,
            application_date=permit.application_date,
            start_date=permit.start_date,
            expiry_date=permit.expiry_date,
            qr_code=permit.qr_code,
            decision_reason=permit.decision_reason,
            suspension_cause=permit.suspension_cause,
            is_reminder_sent=permit.is_reminder_sent,
        )

    def _first(self, clause: str, value: str) -> ParkingPermit | None:
        rows = self._select(clause, value)
        return self._to_permit(rows[0]) if rows else None

    @staticmethod
    def _to_permit(row: Row) -> ParkingPermit:
        cause = row["suspension_cause"]
        return ParkingPermit(
            vehicle_id=row["vehicle_id"],
            member_id=row["owner_id"],
            plate_number=row["plate_number"],
            permit_type=PermitType(row["type"]),
            application_date=to_date(row["application_date"]),
            permit_id=row["permit_id"],
            status=PermitStatus(row["status"]),
            start_date=to_date(row["start_date"]),
            expiry_date=to_date(row["expiry_date"]),
            qr_code=row["qr_code"],
            decision_reason=row["decision_reason"],
            suspension_cause=SuspensionCause(cause) if cause else None,
            is_reminder_sent=bool(row["is_reminder_sent"]),
        )


class SqliteVehicleRepository(SqliteRepository, IVehicleRepository):
    table = "vehicles"
    key = "vehicle_id"

    def __init__(self, database: Database, permits: SqlitePermitRepository) -> None:
        super().__init__(database)
        self._permits = permits

    def find_by_id(self, vehicle_id: str) -> Vehicle | None:
        return self._first("WHERE vehicle_id = ?", vehicle_id)

    def find_active_by_plate(self, plate_number: str) -> Vehicle | None:
        return self._first("WHERE plate_number = ? AND is_active = 1", plate_number)

    def find_by_owner(self, owner_id: str) -> list[Vehicle]:
        rows = self._select("WHERE owner_id = ? ORDER BY rowid", owner_id)
        return [self._to_vehicle(row) for row in rows]

    def save(self, vehicle: Vehicle) -> None:
        self._upsert(
            vehicle_id=vehicle.vehicle_id,
            owner_id=vehicle.owner_id,
            plate_number=vehicle.plate_number,
            make=vehicle.make,
            model=vehicle.model,
            color=vehicle.color,
            is_active=vehicle.is_active,
        )

    def _first(self, clause: str, value: str) -> Vehicle | None:
        rows = self._select(clause, value)
        return self._to_vehicle(rows[0]) if rows else None

    def _to_vehicle(self, row: Row) -> Vehicle:
        return Vehicle(
            owner_id=row["owner_id"],
            plate_number=row["plate_number"],
            make=row["make"],
            model=row["model"],
            color=row["color"],
            vehicle_id=row["vehicle_id"],
            is_active=bool(row["is_active"]),
            permits=self._permits.find_by_vehicle(row["vehicle_id"]),
        )


class SqliteUserRepository(SqliteRepository, IUserRepository):
    table = "users"
    key = "user_id"

    def __init__(
        self, database: Database, vehicles: SqliteVehicleRepository, fines: IFineRepository
    ) -> None:
        super().__init__(database)
        self._vehicles = vehicles
        self._fines = fines

    def find_by_id(self, user_id: str) -> User | None:
        return self._first("WHERE user_id = ?", user_id)

    def find_by_email(self, email: str) -> User | None:
        return self._first("WHERE email = ?", email.strip().lower())

    def find_member_by_university_id(self, university_id: str) -> UniversityMember | None:
        return self._first("WHERE university_id = ?", university_id.strip())

    def find_by_role(self, role: UserRole) -> list[User]:
        return [self._to_user(row) for row in self._select("WHERE role = ? ORDER BY name", role)]

    def save(self, user: User) -> None:
        self._upsert(
            user_id=user.user_id,
            role=user.role,
            name=user.name,
            email=user.email,
            phone=user.phone,
            contact_email=user.contact_email,
            university_id=user.university_id if isinstance(user, UniversityMember) else None,
        )

    def _first(self, clause: str, value: str) -> User | None:
        rows = self._select(clause, value)
        return self._to_user(rows[0]) if rows else None

    def _to_user(self, row: Row) -> User:
        role = UserRole(row["role"])
        details = {}
        if role in (UserRole.STUDENT, UserRole.STAFF):
            details["vehicles"] = self._vehicles.find_by_owner(row["user_id"])
            details["fines"] = self._fines.find_by_member(row["user_id"])
        return create_user(
            role,
            name=row["name"],
            email=row["email"],
            phone=row["phone"],
            contact_email=row["contact_email"],
            user_id=row["user_id"],
            university_id=row["university_id"],
            **details,
        )


class _VisitorTable(SqliteRepository):
    table = "visitors"
    key = "visitor_id"

    def find(self, visitor_id: str) -> Visitor:
        row = self._select("WHERE visitor_id = ?", visitor_id)[0]
        return Visitor(
            row["full_name"], row["phone"], row["plate_number"], visitor_id=row["visitor_id"]
        )

    def save(self, visitor: Visitor) -> None:
        self._upsert(
            visitor_id=visitor.visitor_id,
            full_name=visitor.full_name,
            phone=visitor.phone,
            plate_number=visitor.plate_number,
        )


class SqliteVisitorPassRepository(SqliteRepository, IVisitorPassRepository):
    table = "visitor_passes"
    key = "pass_id"

    def __init__(self, database: Database) -> None:
        super().__init__(database)
        self._visitors = _VisitorTable(database)

    def find_by_id(self, pass_id: str) -> VisitorPass | None:
        return self._first("WHERE pass_id = ?", pass_id)

    def find_by_qr(self, qr_code: str) -> VisitorPass | None:
        return self._first("WHERE qr_code = ?", qr_code)

    def find_by_plate_and_date(self, plate_number: str, visit_date: date) -> VisitorPass | None:
        return self._first(
            "WHERE visitor_id IN (SELECT visitor_id FROM visitors WHERE plate_number = ?) "
            "AND visit_date = ? AND status <> ? ORDER BY rowid DESC",
            plate_number,
            visit_date,
            PassStatus.CANCELLED,
        )

    def find_by_host(self, host_id: str) -> list[VisitorPass]:
        rows = self._select("WHERE host_id = ? ORDER BY visit_date DESC, rowid DESC", host_id)
        return [self._to_pass(row) for row in rows]

    def count_for_host(self, host_id: str, visit_date: date) -> int:
        return len(
            self._select(
                "WHERE host_id = ? AND visit_date = ? AND status <> ?",
                host_id,
                visit_date,
                PassStatus.CANCELLED,
            )
        )

    def find_unused_before(self, day: date) -> list[VisitorPass]:
        rows = self._select("WHERE status = ? AND visit_date < ?", PassStatus.ISSUED, day)
        return [self._to_pass(row) for row in rows]

    def save(self, visitor_pass: VisitorPass) -> None:
        self._visitors.save(visitor_pass.visitor)
        self._upsert(
            pass_id=visitor_pass.pass_id,
            host_id=visitor_pass.host_id,
            visitor_id=visitor_pass.visitor.visitor_id,
            visit_date=visitor_pass.visit_date,
            purpose=visitor_pass.purpose,
            qr_code=visitor_pass.qr_code,
            status=visitor_pass.status,
        )

    def _first(self, clause: str, *parameters) -> VisitorPass | None:
        rows = self._select(clause, *parameters)
        return self._to_pass(rows[0]) if rows else None

    def _to_pass(self, row: Row) -> VisitorPass:
        return VisitorPass(
            host_id=row["host_id"],
            visitor=self._visitors.find(row["visitor_id"]),
            visit_date=to_date(row["visit_date"]),
            purpose=row["purpose"],
            pass_id=row["pass_id"],
            qr_code=row["qr_code"],
            status=PassStatus(row["status"]),
        )
