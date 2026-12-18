"""Violation recorded by a security officer."""
from datetime import date, datetime

from .common import new_id, require_text
from .enums import ViolationType
from .fine import Fine
from .plate import normalize_plate


class Violation:
    """A parking offence. It results in a fine only if somebody is responsible."""

    def __init__(
        self,
        plate_number: str,
        violation_type: ViolationType,
        location: str,
        recorded_at: datetime,
        recorded_by: str,
        *,
        evidence_photo: str | None = None,
        needs_follow_up: bool = False,
        violation_id: str | None = None,
    ) -> None:
        self._violation_id = violation_id or new_id("VIO")
        self._plate_number = normalize_plate(plate_number)
        self._type = violation_type
        self._location = require_text(location, "Location", 120)
        self._recorded_at = recorded_at
        self._recorded_by = recorded_by
        self._evidence_photo = evidence_photo
        self._needs_follow_up = needs_follow_up

    @property
    def violation_id(self) -> str:
        return self._violation_id

    @property
    def plate_number(self) -> str:
        return self._plate_number

    @property
    def type(self) -> ViolationType:
        return self._type

    @property
    def location(self) -> str:
        return self._location

    @property
    def recorded_at(self) -> datetime:
        return self._recorded_at

    @property
    def recorded_by(self) -> str:
        return self._recorded_by

    @property
    def evidence_photo(self) -> str | None:
        return self._evidence_photo

    @property
    def needs_follow_up(self) -> bool:
        return self._needs_follow_up

    def issue_fine(self, member_id: str, amount: float, due_date: date) -> Fine:
        """Create the fine of this violation, charged to the responsible member."""
        return Fine(
            violation_id=self._violation_id,
            member_id=member_id,
            amount=amount,
            issue_date=self._recorded_at.date(),
            due_date=due_date,
        )

    def flag_for_follow_up(self) -> None:
        """Nobody in CPMS is responsible for this plate (FR10)."""
        self._needs_follow_up = True

    def get_description(self) -> str:
        return f"{self._type.label} at {self._location} ({self._plate_number})"
