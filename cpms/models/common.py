"""Small helpers shared by the domain classes: ids, text checks and dates."""
import uuid
from datetime import date, timedelta

from ..errors import ValidationError

# Assumed academic calendar: (month, day) on which each semester ends.
_SEMESTER_ENDS = ((1, 31), (6, 30), (8, 31))  # fall, spring, summer


def new_id(prefix: str) -> str:
    """Return a unique, readable identifier such as 'VEH-3F9A1C77B2'."""
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def require_text(value: str | None, field: str, max_length: int = 200) -> str:
    """Return the trimmed text or raise if it is blank or too long."""
    text = (value or "").strip()
    if not text:
        raise ValidationError(f"{field} is required.")
    if len(text) > max_length:
        raise ValidationError(f"{field} must be at most {max_length} characters.")
    return text


def semester_end(day: date) -> date:
    """Last day of the semester that contains `day` (BR5)."""
    for month, last_day in _SEMESTER_ENDS:
        end = date(day.year, month, last_day)
        if day <= end:
            return end
    return date(day.year + 1, 1, 31)


def add_one_year(day: date) -> date:
    """Same calendar day next year (29 February becomes 28 February)."""
    try:
        return day.replace(year=day.year + 1)
    except ValueError:
        return day.replace(year=day.year + 1, day=28)


def working_days_between(start: date, end: date) -> int:
    """Working days (Sunday-Thursday, A5) after `start`, up to and including `end`."""
    friday, saturday = 4, 5
    days = (start + timedelta(days=n) for n in range(1, (end - start).days + 1))
    return sum(day.weekday() not in (friday, saturday) for day in days)
