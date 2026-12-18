"""Clock implementations."""
from datetime import datetime, timedelta

from ..errors import ValidationError
from ..repositories.interfaces import ISettingsRepository
from .interfaces import Clock


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now()


class DemoClock(Clock):
    """Real time plus a number of days chosen on the 'Demo clock' page.

    It lets a tester see what happens on the due date of a fine or the expiry
    date of a permit without waiting for it. Used only when DEMO_MODE is on.
    """

    _SETTING = "demo_clock_offset_days"
    MAX_STEP_DAYS = 400

    def __init__(self, base: Clock, settings: ISettingsRepository) -> None:
        self._base = base
        self._settings = settings

    @property
    def offset_days(self) -> int:
        return int(self._settings.get(self._SETTING, "0"))

    def now(self) -> datetime:
        return self._base.now() + timedelta(days=self.offset_days)

    def advance(self, days: int) -> None:
        """Move forward only: going back would contradict dates already stored."""
        if not 1 <= days <= self.MAX_STEP_DAYS:
            raise ValidationError(f"Choose between 1 and {self.MAX_STEP_DAYS} days.")
        self._settings.set(self._SETTING, str(self.offset_days + days))
