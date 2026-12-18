"""Reports (FR14). A new report is a new subclass; nothing else changes (OCP)."""
import csv
import io
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from ..models import (
    AccessResult,
    FineStatus,
    GateDirection,
    ParkingSession,
    PermitStatus,
    PermitType,
    ViolationType,
)
from ..repositories.interfaces import (
    IFineRepository,
    IGateEventRepository,
    IPermitRepository,
    ISessionRepository,
    IViolationRepository,
    IZoneRepository,
)

Row = list[str | int | float]


@dataclass(frozen=True)
class ReportResult:
    """A finished report. The last row holds the totals."""

    title: str
    start: date
    end: date
    headers: list[str]
    rows: list[Row]
    totals: Row

    def to_csv(self) -> str:
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\r\n")
        writer.writerow(self.headers)
        writer.writerows([_safe_cell(cell) for cell in row] for row in [*self.rows, self.totals])
        return output.getvalue()


class Report(ABC):
    """Template for all reports: subclasses supply headers, rows and totals."""

    name: str
    title: str
    headers: list[str]

    def generate(self, start: date, end: date) -> ReportResult:
        """Build the report for the days `start` to `end`, both included."""
        first = datetime.combine(start, time.min)
        after_last = datetime.combine(end + timedelta(days=1), time.min)
        rows = self._build_rows(first, after_last)
        return ReportResult(
            self.title, start, end, self.headers, rows, self._build_totals(rows)
        )

    @abstractmethod
    def _build_rows(self, start: datetime, end: datetime) -> list[Row]:
        """One row per group, for the period [start, end)."""

    def _build_totals(self, rows: list[Row]) -> Row:
        """Sum every column after the label."""
        columns = zip(*(row[1:] for row in rows), strict=True)
        totals = [sum(column) for column in columns] or [0] * (len(self.headers) - 1)
        return ["Total", *totals]


class OccupancyReport(Report):
    name = "occupancy"
    title = "Occupancy"
    headers = ["Zone", "Entries", "Exits", "Denied", "Redirected", "Peak vehicles"]

    def __init__(
        self,
        zones: IZoneRepository,
        sessions: ISessionRepository,
        events: IGateEventRepository,
    ) -> None:
        self._zones = zones
        self._sessions = sessions
        self._events = events

    def _build_rows(self, start: datetime, end: datetime) -> list[Row]:
        sessions = self._sessions.find_overlapping(start, end)
        refusals = Counter(
            (event.zone_id, event.result)
            for event in self._events.find_between(start, end)
            if event.direction is GateDirection.ENTRY
        )
        rows = []
        for zone in self._zones.find_all():
            stays = [session for session in sessions if session.zone_id == zone.zone_id]
            rows.append(
                [
                    zone.name,
                    sum(stay.entry_time >= start for stay in stays),
                    sum(stay.exit_time is not None and stay.exit_time < end for stay in stays),
                    refusals[zone.zone_id, AccessResult.DENIED],
                    refusals[zone.zone_id, AccessResult.REDIRECTED],
                    _peak_occupancy(stays),
                ]
            )
        return rows

    def _build_totals(self, rows: list[Row]) -> Row:
        # Zones peak at different moments, so their peaks must not be added up.
        return [*super()._build_totals(rows)[:-1], "-"]


class PermitReport(Report):
    name = "permits"
    title = "Permit applications"
    headers = ["Permit type", *(status.label for status in PermitStatus), "All"]

    def __init__(self, permits: IPermitRepository) -> None:
        self._permits = permits

    def _build_rows(self, start: datetime, end: datetime) -> list[Row]:
        counts = Counter(
            (permit.type, permit.status)
            for permit in self._permits.find_by_status(*PermitStatus)
            if start.date() <= permit.application_date < end.date()
        )
        rows = []
        for permit_type in PermitType:
            by_status = [counts[permit_type, status] for status in PermitStatus]
            rows.append([permit_type.label, *by_status, sum(by_status)])
        return rows


class ViolationReport(Report):
    name = "violations"
    title = "Violations and fines"
    headers = [
        "Violation type", "Violations", "Fines", "Fined (EGP)", "Paid (EGP)", "Waived (EGP)",
        "Outstanding (EGP)",
    ]

    def __init__(self, violations: IViolationRepository, fines: IFineRepository) -> None:
        self._violations = violations
        self._fines = fines

    def _build_rows(self, start: datetime, end: datetime) -> list[Row]:
        violations = self._violations.find_between(start, end)
        rows = []
        for violation_type in ViolationType:
            of_type = [v for v in violations if v.type is violation_type]
            found = [self._fines.find_by_violation(v.violation_id) for v in of_type]
            fines = [fine for fine in found if fine]
            fined = sum(fine.amount for fine in fines)
            paid = sum(fine.amount for fine in fines if fine.status is FineStatus.PAID)
            waived = sum(fine.amount for fine in fines if fine.status is FineStatus.WAIVED)
            outstanding = fined - paid - waived
            rows.append(
                [violation_type.label, len(of_type), len(fines), fined, paid, waived, outstanding]
            )
        return rows


def _peak_occupancy(sessions: list[ParkingSession]) -> int:
    """Highest number of vehicles parked at the same moment."""
    changes = [(session.entry_time, 1) for session in sessions]
    changes += [(session.exit_time, -1) for session in sessions if session.exit_time]
    peak = current = 0
    for _, change in sorted(changes):  # at the same instant, exits (-1) come first
        current += change
        peak = max(peak, current)
    return peak


def _safe_cell(cell: str | int | float) -> str | int | float:
    """Stop a zone called '=1+1' from being run as a formula by a spreadsheet."""
    if isinstance(cell, str) and cell[:1] in ("=", "+", "@", "\t", "\r"):
        return f"'{cell}"
    return cell
