"""SQLite repositories for violations, fines, payments and the fine schedule."""
from datetime import datetime
from sqlite3 import Row

from ..models import Fine, FineStatus, Payment, PaymentStatus, Violation, ViolationType
from .database import SqliteRepository, to_date, to_datetime
from .interfaces import (
    IFineRepository,
    IFineScheduleRepository,
    IPaymentRepository,
    IViolationRepository,
)


class SqliteViolationRepository(SqliteRepository, IViolationRepository):
    table = "violations"
    key = "violation_id"

    def find_by_id(self, violation_id: str) -> Violation | None:
        rows = self._select("WHERE violation_id = ?", violation_id)
        return self._to_violation(rows[0]) if rows else None

    def find_recent(self, limit: int) -> list[Violation]:
        rows = self._select("ORDER BY recorded_at DESC LIMIT ?", limit)
        return [self._to_violation(row) for row in rows]

    def find_between(self, start: datetime, end: datetime) -> list[Violation]:
        rows = self._select("WHERE recorded_at >= ? AND recorded_at < ?", start, end)
        return [self._to_violation(row) for row in rows]

    def exists_since(
        self, plate_number: str, violation_type: ViolationType, since: datetime
    ) -> bool:
        return bool(
            self._select(
                "WHERE plate_number = ? AND type = ? AND recorded_at >= ? LIMIT 1",
                plate_number,
                violation_type,
                since,
            )
        )

    def save(self, violation: Violation) -> None:
        self._upsert(
            violation_id=violation.violation_id,
            plate_number=violation.plate_number,
            type=violation.type,
            location=violation.location,
            recorded_at=violation.recorded_at,
            recorded_by=violation.recorded_by,
            evidence_photo=violation.evidence_photo,
            needs_follow_up=violation.needs_follow_up,
        )

    @staticmethod
    def _to_violation(row: Row) -> Violation:
        return Violation(
            plate_number=row["plate_number"],
            violation_type=ViolationType(row["type"]),
            location=row["location"],
            recorded_at=to_datetime(row["recorded_at"]),
            recorded_by=row["recorded_by"],
            evidence_photo=row["evidence_photo"],
            needs_follow_up=bool(row["needs_follow_up"]),
            violation_id=row["violation_id"],
        )


class SqliteFineRepository(SqliteRepository, IFineRepository):
    table = "fines"
    key = "fine_id"

    def find_by_id(self, fine_id: str) -> Fine | None:
        rows = self._select("WHERE fine_id = ?", fine_id)
        return self._to_fine(rows[0]) if rows else None

    def find_by_violation(self, violation_id: str) -> Fine | None:
        rows = self._select("WHERE violation_id = ?", violation_id)
        return self._to_fine(rows[0]) if rows else None

    def find_by_member(self, member_id: str) -> list[Fine]:
        rows = self._select("WHERE member_id = ? ORDER BY issue_date DESC, rowid DESC", member_id)
        return [self._to_fine(row) for row in rows]

    def find_by_status(self, status: FineStatus) -> list[Fine]:
        rows = self._select("WHERE status = ? ORDER BY issue_date, rowid", status)
        return [self._to_fine(row) for row in rows]

    def save(self, fine: Fine) -> None:
        self._upsert(
            fine_id=fine.fine_id,
            violation_id=fine.violation_id,
            member_id=fine.member_id,
            amount=fine.amount,
            issue_date=fine.issue_date,
            due_date=fine.due_date,
            status=fine.status,
            appeal_reason=fine.appeal_reason,
        )

    @staticmethod
    def _to_fine(row: Row) -> Fine:
        return Fine(
            violation_id=row["violation_id"],
            member_id=row["member_id"],
            amount=row["amount"],
            issue_date=to_date(row["issue_date"]),
            due_date=to_date(row["due_date"]),
            fine_id=row["fine_id"],
            status=FineStatus(row["status"]),
            appeal_reason=row["appeal_reason"],
        )


class SqlitePaymentRepository(SqliteRepository, IPaymentRepository):
    table = "payments"
    key = "payment_id"

    def find_by_fine(self, fine_id: str) -> list[Payment]:
        rows = self._select("WHERE fine_id = ? ORDER BY rowid DESC", fine_id)
        return [
            Payment(
                fine_id=row["fine_id"],
                amount=row["amount"],
                payment_id=row["payment_id"],
                paid_at=to_datetime(row["paid_at"]),
                transaction_ref=row["transaction_ref"],
                status=PaymentStatus(row["status"]),
                failure_reason=row["failure_reason"],
            )
            for row in rows
        ]

    def save(self, payment: Payment) -> None:
        self._upsert(
            payment_id=payment.payment_id,
            fine_id=payment.fine_id,
            amount=payment.amount,
            paid_at=payment.paid_at,
            transaction_ref=payment.transaction_ref,
            status=payment.status,
            failure_reason=payment.failure_reason,
        )


class SqliteFineScheduleRepository(SqliteRepository, IFineScheduleRepository):
    table = "fine_schedule"
    key = "violation_type"

    DEFAULT_AMOUNT = 200.0

    def get_amount(self, violation_type: ViolationType) -> float:
        return self.get_all()[violation_type]

    def get_all(self) -> dict[ViolationType, float]:
        stored = {row["violation_type"]: row["amount"] for row in self._select()}
        return {t: stored.get(t.value, self.DEFAULT_AMOUNT) for t in ViolationType}

    def set_amount(self, violation_type: ViolationType, amount: float) -> None:
        self._upsert(violation_type=violation_type, amount=amount)
