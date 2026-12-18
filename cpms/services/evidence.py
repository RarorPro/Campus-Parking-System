"""Storage of evidence photos attached to violations."""
import secrets
from pathlib import Path

from ..errors import ValidationError

_SIGNATURES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png"}


class EvidenceStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def save(self, content: bytes) -> str | None:
        """Store a photo under a random name; returns None if no file was chosen.

        The type comes from the file's first bytes, never from its name.
        """
        if not content:
            return None
        for signature, extension in _SIGNATURES.items():
            if content.startswith(signature):
                name = secrets.token_hex(16) + extension
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / name).write_bytes(content)
                return name
        raise ValidationError("The photo must be a JPEG or PNG image.")

    def discard(self, name: str | None) -> None:
        """Delete a photo whose violation was not saved after all."""
        if name:
            (self.folder / name).unlink(missing_ok=True)
