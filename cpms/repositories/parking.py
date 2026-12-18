"""SQLite repositories for zones, gates, parking sessions and gate events."""
from datetime import datetime
from sqlite3 import Row

from ..models import (
    AccessResult,
    Gate,
    GateDirection,
    GateEvent,
    ParkingSession,
    ParkingZone,
    PermitType,
    SessionStatus,
)
from .database import SqliteRepository, to_datetime
from .interfaces import (
    IGateEventRepository,
    IGateRepository,
    ISessionRepository,
    IZoneRepository,
)


class SqliteZoneRepository(SqliteRepository, IZoneRepository):
    table = "zones"
    key = "zone_id"

    def find_by_id(self, zone_id: str) -> ParkingZone | None:
        rows = self._select("WHERE zone_id = ?", zone_id)
        return self._to_zone(rows[0]) if rows else None

    def find_by_name(self, name: str) -> ParkingZone | None:
        rows = self._select("WHERE name = ? COLLATE NOCASE", name.strip())
        return self._to_zone(rows[0]) if rows else None

    def find_all(self) -> list[ParkingZone]:
        return [self._to_zone(row) for row in self._select("ORDER BY name")]

    def save(self, zone: ParkingZone) -> None:
        self._upsert(
            zone_id=zone.zone_id,
            name=zone.name,
            capacity=zone.capacity,
            occupied_count=zone.occupied_count,
            allowed_permit_types=",".join(sorted(t.value for t in zone.allowed_permit_types)),
            is_visitor_zone=zone.is_visitor_zone,
            position_x=zone.position[0],
            position_y=zone.position[1],
        )

    @staticmethod
    def _to_zone(row: Row) -> ParkingZone:
        types = row["allowed_permit_types"]
        return ParkingZone(
            name=row["name"],
            capacity=row["capacity"],
            allowed_permit_types={PermitType(t) for t in types.split(",")} if types else set(),
            is_visitor_zone=bool(row["is_visitor_zone"]),
            position=(row["position_x"], row["position_y"]),
            zone_id=row["zone_id"],
            occupied_count=row["occupied_count"],
        )


class SqliteGateRepository(SqliteRepository, IGateRepository):
    table = "gates"
    key = "gate_id"

    def find_by_id(self, gate_id: str) -> Gate | None:
        rows = self._select("WHERE gate_id = ?", gate_id)
        return self._to_gate(rows[0]) if rows else None

    def find_all(self) -> list[Gate]:
        return [self._to_gate(row) for row in self._select("ORDER BY location")]

    def save(self, gate: Gate) -> None:
        self._upsert(
            gate_id=gate.gate_id,
            zone_id=gate.zone_id,
            location=gate.location,
            direction=gate.direction,
            is_online=gate.is_online,
            is_barrier_open=gate.is_barrier_open,
            display_text=gate.display_text,
        )

    @staticmethod
    def _to_gate(row: Row) -> Gate:
        return Gate(
            zone_id=row["zone_id"],
            location=row["location"],
            direction=GateDirection(row["direction"]),
            gate_id=row["gate_id"],
            is_online=bool(row["is_online"]),
            is_barrier_open=bool(row["is_barrier_open"]),
            display_text=row["display_text"],
        )


class SqliteSessionRepository(SqliteRepository, ISessionRepository):
    table = "sessions"
    key = "session_id"

    def find_by_id(self, session_id: str) -> ParkingSession | None:
        rows = self._select("WHERE session_id = ?", session_id)
        return self._to_session(rows[0]) if rows else None

    def find_open_by_plate(self, plate_number: str) -> ParkingSession | None:
        rows = self._select(
            "WHERE plate_number = ? AND status <> ?", plate_number, SessionStatus.CLOSED
        )
        return self._to_session(rows[0]) if rows else None

    def find_open(self) -> list[ParkingSession]:
        rows = self._select("WHERE status <> ? ORDER BY entry_time DESC", SessionStatus.CLOSED)
        return [self._to_session(row) for row in rows]

    def find_overlapping(self, start: datetime, end: datetime) -> list[ParkingSession]:
        rows = self._select(
            "WHERE entry_time < ? AND (exit_time IS NULL OR exit_time >= ?)", end, start
        )
        return [self._to_session(row) for row in rows]

    def save(self, session: ParkingSession) -> None:
        self._upsert(
            session_id=session.session_id,
            plate_number=session.plate_number,
            zone_id=session.zone_id,
            gate_id=session.gate_id,
            entry_time=session.entry_time,
            allowed_until=session.allowed_until,
            exit_time=session.exit_time,
            credential_id=session.credential_id,
            is_manual_override=session.is_manual_override,
            status=session.status,
        )

    @staticmethod
    def _to_session(row: Row) -> ParkingSession:
        return ParkingSession(
            plate_number=row["plate_number"],
            zone_id=row["zone_id"],
            gate_id=row["gate_id"],
            entry_time=to_datetime(row["entry_time"]),
            allowed_until=to_datetime(row["allowed_until"]),
            credential_id=row["credential_id"],
            is_manual_override=bool(row["is_manual_override"]),
            session_id=row["session_id"],
            exit_time=to_datetime(row["exit_time"]),
            status=SessionStatus(row["status"]),
        )


class SqliteGateEventRepository(SqliteRepository, IGateEventRepository):
    table = "gate_events"
    key = "event_id"

    def add(self, event: GateEvent) -> None:
        self._upsert(
            event_id=event.event_id,
            gate_id=event.gate_id,
            zone_id=event.zone_id,
            direction=event.direction,
            result=event.result,
            message=event.message,
            plate_number=event.plate_number,
            occurred_at=event.occurred_at,
        )

    def find_recent(self, limit: int) -> list[GateEvent]:
        rows = self._select("ORDER BY occurred_at DESC, rowid DESC LIMIT ?", limit)
        return [self._to_event(row) for row in rows]

    def find_between(self, start: datetime, end: datetime) -> list[GateEvent]:
        rows = self._select("WHERE occurred_at >= ? AND occurred_at < ?", start, end)
        return [self._to_event(row) for row in rows]

    @staticmethod
    def _to_event(row: Row) -> GateEvent:
        return GateEvent(
            gate_id=row["gate_id"],
            zone_id=row["zone_id"],
            direction=GateDirection(row["direction"]),
            result=AccessResult(row["result"]),
            message=row["message"],
            plate_number=row["plate_number"],
            occurred_at=to_datetime(row["occurred_at"]),
            event_id=row["event_id"],
        )
