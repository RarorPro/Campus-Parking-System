"""SQLite repositories for notifications, deliveries, the audit log and settings."""
from sqlite3 import Row

from ..models import AuditLogEntry, Channel, Delivery, Notification
from .database import SqliteRepository, to_datetime
from .interfaces import (
    IAuditLogRepository,
    IDeliveryRepository,
    INotificationRepository,
    ISettingsRepository,
)


class SqliteNotificationRepository(SqliteRepository, INotificationRepository):
    table = "notifications"
    key = "notification_id"

    def add(self, notification: Notification) -> None:
        self._upsert(
            notification_id=notification.notification_id,
            user_id=notification.user_id,
            message=notification.message,
            sent_at=notification.sent_at,
            is_read=notification.is_read,
        )

    def find_by_user(self, user_id: str, limit: int) -> list[Notification]:
        rows = self._select(
            "WHERE user_id = ? ORDER BY sent_at DESC, rowid DESC LIMIT ?", user_id, limit
        )
        return [
            Notification(
                user_id=row["user_id"],
                message=row["message"],
                sent_at=to_datetime(row["sent_at"]),
                is_read=bool(row["is_read"]),
                notification_id=row["notification_id"],
            )
            for row in rows
        ]

    def count_unread(self, user_id: str) -> int:
        return len(self._select("WHERE user_id = ? AND is_read = 0", user_id))

    def mark_all_read(self, user_id: str) -> None:
        self._database.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user_id,))


class SqliteDeliveryRepository(SqliteRepository, IDeliveryRepository):
    table = "deliveries"
    key = "delivery_id"

    def save(self, delivery: Delivery) -> None:
        self._upsert(
            delivery_id=delivery.delivery_id,
            recipient=delivery.recipient,
            channel=delivery.channel,
            message=delivery.message,
            created_at=delivery.created_at,
            is_delivered=delivery.is_delivered,
        )

    def find_recent(self, limit: int) -> list[Delivery]:
        rows = self._select("ORDER BY created_at DESC, rowid DESC LIMIT ?", limit)
        return [self._to_delivery(row) for row in rows]

    def find_undelivered(self) -> list[Delivery]:
        rows = self._select("WHERE is_delivered = 0 ORDER BY created_at")
        return [self._to_delivery(row) for row in rows]

    @staticmethod
    def _to_delivery(row: Row) -> Delivery:
        return Delivery(
            recipient=row["recipient"],
            channel=Channel(row["channel"]),
            message=row["message"],
            created_at=to_datetime(row["created_at"]),
            is_delivered=bool(row["is_delivered"]),
            delivery_id=row["delivery_id"],
        )


class SqliteAuditLogRepository(SqliteRepository, IAuditLogRepository):
    table = "audit_log"
    key = "sequence"

    def append(self, entry: AuditLogEntry) -> None:
        # A plain INSERT: reusing a sequence number must fail, never overwrite.
        self._database.execute(
            "INSERT INTO audit_log VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                entry.sequence,
                entry.action,
                entry.performed_by,
                entry.timestamp.isoformat(),
                entry.details,
                entry.previous_hash,
                entry.entry_hash,
            ),
        )

    def find_last(self) -> AuditLogEntry | None:
        rows = self._select("ORDER BY sequence DESC LIMIT 1")
        return self._to_entry(rows[0]) if rows else None

    def find_all(self) -> list[AuditLogEntry]:
        return [self._to_entry(row) for row in self._select("ORDER BY sequence")]

    @staticmethod
    def _to_entry(row: Row) -> AuditLogEntry:
        return AuditLogEntry(
            sequence=row["sequence"],
            action=row["action"],
            performed_by=row["performed_by"],
            timestamp=to_datetime(row["timestamp"]),
            details=row["details"],
            previous_hash=row["previous_hash"],
            entry_hash=row["entry_hash"],
        )


class SqliteSettingsRepository(SqliteRepository, ISettingsRepository):
    table = "settings"
    key = "name"

    def get(self, name: str, default: str) -> str:
        rows = self._select("WHERE name = ?", name)
        return rows[0]["value"] if rows else default

    def set(self, name: str, value: str) -> None:
        self._upsert(name=name, value=value)
