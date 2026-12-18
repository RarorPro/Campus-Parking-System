"""ParkingZone: capacity, occupancy and admission rules."""
from collections.abc import Set
from math import hypot

from ..errors import BusinessRuleError, ValidationError
from .common import new_id, require_text
from .enums import PermitType


class ParkingZone:
    """A parking area. Occupancy is derived from entry and exit events (A8)."""

    MAX_CAPACITY = 100_000

    def __init__(
        self,
        name: str,
        capacity: int,
        allowed_permit_types: Set[PermitType],
        is_visitor_zone: bool = False,
        position: tuple[float, float] = (0.0, 0.0),
        *,
        zone_id: str | None = None,
        occupied_count: int = 0,
    ) -> None:
        self._zone_id = zone_id or new_id("ZON")
        self._occupied_count = occupied_count
        self.configure(name, capacity, allowed_permit_types, is_visitor_zone, position)

    @property
    def zone_id(self) -> str:
        return self._zone_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def occupied_count(self) -> int:
        return self._occupied_count

    @property
    def allowed_permit_types(self) -> frozenset[PermitType]:
        return self._allowed_permit_types

    @property
    def is_visitor_zone(self) -> bool:
        return self._is_visitor_zone

    @property
    def position(self) -> tuple[float, float]:
        """Map coordinates in metres, used to find the nearest alternative (FR8)."""
        return self._position

    @property
    def occupancy_percent(self) -> int:
        return min(100, round(100 * self._occupied_count / self._capacity))

    def configure(
        self,
        name: str,
        capacity: int,
        allowed_permit_types: Set[PermitType],
        is_visitor_zone: bool,
        position: tuple[float, float],
    ) -> None:
        """Validate everything first, then apply, so a failure changes nothing."""
        name = require_text(name, "Zone name", 60)
        if not 1 <= capacity <= self.MAX_CAPACITY:
            raise ValidationError("Capacity must be a whole number greater than zero.")
        if not allowed_permit_types and not is_visitor_zone:
            raise ValidationError("A zone must accept at least one permit type or visitors.")
        self._name = name
        self._capacity = capacity
        self._allowed_permit_types = frozenset(allowed_permit_types)
        self._is_visitor_zone = is_visitor_zone
        self._position = position

    def get_available_spaces(self) -> int:
        """Never negative, even if the capacity was reduced below the occupancy."""
        return max(0, self._capacity - self._occupied_count)

    def is_full(self) -> bool:
        return self.get_available_spaces() == 0

    def accepts(self, permit_type: PermitType) -> bool:
        return permit_type in self._allowed_permit_types

    def distance_to(self, other: "ParkingZone") -> float:
        return hypot(
            self._position[0] - other.position[0], self._position[1] - other.position[1]
        )

    def increment_occupancy(self) -> None:
        self._occupied_count += 1

    def decrement_occupancy(self) -> None:
        if self._occupied_count == 0:
            raise BusinessRuleError(f"{self._name} is already empty.")
        self._occupied_count -= 1
