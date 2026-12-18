"""Simulated external systems (A9). Replace these classes to connect real ones."""
import hashlib
import hmac
import json
import logging
import secrets
from pathlib import Path

from ..errors import ExternalServiceError, PaymentDeclinedError
from ..models import Channel, UserRole
from .interfaces import (
    DirectoryRecord,
    INotificationService,
    IPaymentGateway,
    IUniversityDirectory,
)

logger = logging.getLogger(__name__)


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Salted scrypt hash in the form 'salt$hash', both in hex (NFR2)."""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split("$")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


class JsonUniversityDirectory(IUniversityDirectory):
    """SIS/HR stand-in that reads people from a JSON file."""

    # Checked when the e-mail is unknown, so that both failures take equally long.
    _UNKNOWN_USER_HASH = hash_password(secrets.token_hex(16))

    def __init__(self, path: Path) -> None:
        self._people = json.loads(path.read_text(encoding="utf-8"))

    def authenticate(self, email: str, password: str) -> DirectoryRecord | None:
        person = next((p for p in self._people if p["email"] == email.strip().lower()), None)
        stored_hash = person["password_hash"] if person else self._UNKNOWN_USER_HASH
        if not verify_password(password, stored_hash) or person is None:
            return None
        return self._to_record(person)

    def verify_member(self, university_id: str) -> bool:
        return any(p["university_id"] == university_id and p["is_active"] for p in self._people)

    def list_records(self) -> list[DirectoryRecord]:
        return [self._to_record(person) for person in self._people]

    @staticmethod
    def _to_record(person: dict) -> DirectoryRecord:
        return DirectoryRecord(
            name=person["name"],
            email=person["email"],
            role=UserRole(person["role"]),
            phone=person["phone"],
            university_id=person["university_id"],
        )


class SimulatedNotificationService(INotificationService):
    """Accepts every message. The Outbox page shows what would have been sent."""

    def send(self, recipient: str, channel: Channel, message: str) -> bool:
        logger.info("%s sent (simulated)", channel.value)
        return True


class SandboxPaymentGateway(IPaymentGateway):
    """Payment gateway in test mode: the token decides the outcome."""

    APPROVED_CARD = "tok_test_approved"
    DECLINED_CARD = "tok_test_declined"

    def charge(self, amount: float, reference: str, card_token: str) -> str:
        if card_token == self.APPROVED_CARD:
            return f"TXN-{secrets.token_hex(8).upper()}"
        if card_token == self.DECLINED_CARD:
            raise PaymentDeclinedError("Card declined by the bank")
        raise ExternalServiceError("The payment gateway rejected the request")
