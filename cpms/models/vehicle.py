"""Vehicle registered by a university member."""
from ..errors import BusinessRuleError
from .common import new_id, require_text
from .enums import PermitStatus
from .permit import ParkingPermit
from .plate import normalize_plate


class Vehicle:
    """A member's vehicle and the permits it has held over time."""

    def __init__(
        self,
        owner_id: str,
        plate_number: str,
        make: str,
        model: str,
        color: str,
        *,
        vehicle_id: str | None = None,
        is_active: bool = True,
        permits: list[ParkingPermit] | None = None,
    ) -> None:
        self._vehicle_id = vehicle_id or new_id("VEH")
        self._owner_id = owner_id
        self._plate_number = normalize_plate(plate_number)
        self._make = require_text(make, "Make", 50)
        self._model = require_text(model, "Model", 50)
        self._color = require_text(color, "Colour", 30)
        self._is_active = is_active
        self._permits = list(permits or [])

    @property
    def vehicle_id(self) -> str:
        return self._vehicle_id

    @property
    def owner_id(self) -> str:
        return self._owner_id

    @property
    def plate_number(self) -> str:
        return self._plate_number

    @property
    def make(self) -> str:
        return self._make

    @property
    def model(self) -> str:
        return self._model

    @property
    def color(self) -> str:
        return self._color

    @property
    def is_active(self) -> bool:
        return self._is_active

    @property
    def permits(self) -> tuple[ParkingPermit, ...]:
        """Every permit of the vehicle, newest first."""
        return tuple(self._permits)

    @property
    def description(self) -> str:
        return f"{self._color} {self._make} {self._model}"

    def get_active_permit(self) -> ParkingPermit | None:
        return next((p for p in self._permits if p.status is PermitStatus.ACTIVE), None)

    def get_open_permit(self) -> ParkingPermit | None:
        """The pending, active or suspended permit; at most one exists (BR2)."""
        return next((p for p in self._permits if p.is_open), None)

    def deactivate(self) -> None:
        if not self._is_active:
            raise BusinessRuleError("The vehicle was already removed.")
        self._is_active = False
