"""Licence-plate format (Egyptian style: letters followed by digits)."""
import re

from ..errors import ValidationError

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_LETTERS = "A-Z\u0621-\u063a\u0641-\u064a"
_PLATE_PATTERN = re.compile(rf"([{_LETTERS}]{{2,4}})([0-9]{{1,4}})")


def normalize_plate(plate: str) -> str:
    """Return the canonical form 'ABC 1234'.

    Spaces, dashes, letter case and Arabic digits do not matter, so the same
    plate typed by a member and read by a camera always compares equal.
    """
    compact = re.sub(r"[\s\-]", "", plate or "").upper().translate(_ARABIC_DIGITS)
    match = _PLATE_PATTERN.fullmatch(compact)
    if not match:
        raise ValidationError(
            "Invalid plate number. Use 2-4 letters followed by 1-4 digits, e.g. ABC 1234."
        )
    return f"{match[1]} {match[2]}"
