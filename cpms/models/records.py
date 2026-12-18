"""Immutable records: notifications, audit entries and gate decisions."""
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar

from .common import new_id
from .enums import AccessResult, Channel, GateDirection


@dataclass(frozen=True)
class Notification:
    """A message in the user's in-app inbox."""

    user_id: str
    message: str
    sent_at: datetime
    is_read: bool = False
    notification_id: str = field(default_factory=lambda: new_id("NOT"))


@dataclass(frozen=True)
class Delivery:
    """A message handed to the external e-mail/SMS service."""

    recipient: str
    channel: Channel
    message: str
    created_at: datetime
    is_delivered: bool
    delivery_id: str = field(default_factory=lambda: new_id("DLV"))


@dataclass(frozen=True)
class AuditLogEntry:
    """One link of the tamper-evident audit chain (FR13, NFR5).

    Each entry stores the hash of the previous one, so changing, reordering or
    removing an earlier entry breaks every link that follows.
    """

    GENESIS_HASH: ClassVar[str] = "0" * 64

    sequence: int
    action: str
    performed_by: str
    timestamp: datetime
    details: str
    previous_hash: str
    entry_hash: str = ""

    def __post_init__(self) -> None:
        if not self.entry_hash:
            object.__setattr__(self, "entry_hash", self.compute_hash())

    def compute_hash(self) -> str:
        content = json.dumps(
            [
                self.sequence,
                self.action,
                self.performed_by,
                self.timestamp.isoformat(),
                self.details,
                self.previous_hash,
            ]
        )
        return hashlib.sha256(content.encode()).hexdigest()

    def follows(self, previous: "AuditLogEntry | None") -> bool:
        """Whether this entry is intact and directly continues `previous`."""
        expected_hash = previous.entry_hash if previous else self.GENESIS_HASH
        expected_sequence = previous.sequence + 1 if previous else 1
        return (
            self.sequence == expected_sequence
            and self.previous_hash == expected_hash
            and self.entry_hash == self.compute_hash()
        )


@dataclass(frozen=True)
class AccessDecision:
    """Answer returned to the gate controller (FR6, FR7)."""

    result: AccessResult
    message: str
    plate_number: str | None = None
    session_id: str | None = None
    alternative_zone: str | None = None


@dataclass(frozen=True)
class GateEvent:
    """Log line of one gate decision, granted or not."""

    gate_id: str
    zone_id: str
    direction: GateDirection
    result: AccessResult
    message: str
    plate_number: str | None
    occurred_at: datetime
    event_id: str = field(default_factory=lambda: new_id("EVT"))
