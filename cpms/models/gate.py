"""Gate: software side of a barrier and its display (CON1)."""
from .common import new_id, require_text
from .enums import GateDirection


class Gate:
    """One lane of a zone. The physical barrier itself is out of scope."""

    def __init__(
        self,
        zone_id: str,
        location: str,
        direction: GateDirection,
        *,
        gate_id: str | None = None,
        is_online: bool = True,
        is_barrier_open: bool = False,
        display_text: str = "Welcome",
    ) -> None:
        self._gate_id = gate_id or new_id("GAT")
        self._zone_id = zone_id
        self._location = require_text(location, "Gate location", 100)
        self._direction = direction
        self._is_online = is_online
        self._is_barrier_open = is_barrier_open
        self._display_text = display_text

    @property
    def gate_id(self) -> str:
        return self._gate_id

    @property
    def zone_id(self) -> str:
        return self._zone_id

    @property
    def location(self) -> str:
        return self._location

    @property
    def direction(self) -> GateDirection:
        return self._direction

    @property
    def is_online(self) -> bool:
        return self._is_online

    @property
    def is_barrier_open(self) -> bool:
        return self._is_barrier_open

    @property
    def display_text(self) -> str:
        return self._display_text

    def open_barrier(self, message: str) -> None:
        self._is_barrier_open = True
        self.display_message(message)

    def deny_access(self, reason: str) -> None:
        self._is_barrier_open = False
        self.display_message(reason)

    def display_message(self, text: str) -> None:
        self._display_text = text

    def set_manual_mode(self, enabled: bool) -> None:
        """In manual mode the gate takes no automatic decisions (FR13)."""
        self._is_online = not enabled
        self._is_barrier_open = False
        self.display_message("Gate offline - see security" if enabled else "Welcome")
