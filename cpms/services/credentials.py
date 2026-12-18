"""How gates find credentials (by QR code or plate) and store their changes."""
from abc import ABC, abstractmethod
from datetime import date

from ..errors import ValidationError
from ..models import AccessCredential, ParkingPermit, VisitorPass, normalize_plate
from ..repositories.interfaces import (
    IPermitRepository,
    IVehicleRepository,
    IVisitorPassRepository,
)


class CredentialResolver(ABC):
    """One way of identifying a vehicle at a gate."""

    @abstractmethod
    def find_credential(self, value: str, today: date) -> AccessCredential | None:
        """The permit or visitor pass behind the value, valid or not."""

    @abstractmethod
    def find_plate(self, value: str, today: date) -> str | None:
        """The plate of the vehicle, or None if it cannot be determined."""


class QrCodeResolver(CredentialResolver):
    def __init__(self, permits: IPermitRepository, passes: IVisitorPassRepository) -> None:
        self._permits = permits
        self._passes = passes

    def find_credential(self, value: str, today: date) -> AccessCredential | None:
        qr_code = value.strip()
        return self._permits.find_by_qr(qr_code) or self._passes.find_by_qr(qr_code)

    def find_plate(self, value: str, today: date) -> str | None:
        credential = self.find_credential(value, today)
        return credential.plate_number if credential else None


class LicensePlateResolver(CredentialResolver):
    def __init__(self, vehicles: IVehicleRepository, passes: IVisitorPassRepository) -> None:
        self._vehicles = vehicles
        self._passes = passes

    def find_credential(self, value: str, today: date) -> AccessCredential | None:
        plate = self.find_plate(value, today)
        if plate is None:
            return None
        vehicle = self._vehicles.find_active_by_plate(plate)
        permit = vehicle.permits[0] if vehicle and vehicle.permits else None
        if permit and permit.is_valid(today):
            return permit
        return self._passes.find_by_plate_and_date(plate, today) or permit

    def find_plate(self, value: str, today: date) -> str | None:
        try:
            return normalize_plate(value)
        except ValidationError:
            return None  # the camera misread the plate


class CredentialStore:
    """Finds and saves any kind of credential. A new kind needs one more entry here."""

    def __init__(self, permits: IPermitRepository, passes: IVisitorPassRepository) -> None:
        self._repositories = {ParkingPermit: permits, VisitorPass: passes}

    def find(self, credential_id: str | None) -> AccessCredential | None:
        if credential_id is None:
            return None
        found = (repo.find_by_id(credential_id) for repo in self._repositories.values())
        return next((credential for credential in found if credential), None)

    def save(self, credential: AccessCredential) -> None:
        self._repositories[type(credential)].save(credential)
