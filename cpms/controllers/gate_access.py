"""GateAccessController: entry, exit, availability and override (FR6-FR8, FR13)."""
from collections.abc import Mapping
from datetime import datetime

from ..errors import BusinessRuleError, NotFoundError
from ..models import (
    AccessCredential,
    AccessDecision,
    AccessResult,
    CredentialType,
    Gate,
    GateDirection,
    GateEvent,
    ParkingSession,
    ParkingZone,
    Permission,
    SessionStatus,
    UserRole,
    next_closing_time,
    normalize_plate,
)
from ..models.common import require_text
from ..repositories.interfaces import (
    IGateEventRepository,
    IGateRepository,
    ISessionRepository,
    IUnitOfWork,
    IZoneRepository,
)
from ..services.credentials import CredentialResolver, CredentialStore
from ..services.interfaces import Clock, IOverstayRecorder
from ..services.support import AccessPolicy, AuditTrail, Notifier


class GateAccessController:
    """Every decision runs in one transaction, so two gates can never sell the same space."""

    def __init__(
        self,
        gates: IGateRepository,
        zones: IZoneRepository,
        sessions: ISessionRepository,
        events: IGateEventRepository,
        credentials: CredentialStore,
        resolvers: Mapping[CredentialType, CredentialResolver],
        overstays: IOverstayRecorder,
        access: AccessPolicy,
        notifier: Notifier,
        audit: AuditTrail,
        work: IUnitOfWork,
        clock: Clock,
    ) -> None:
        self._gates = gates
        self._zones = zones
        self._sessions = sessions
        self._events = events
        self._credentials = credentials
        self._resolvers = resolvers
        self._overstays = overstays
        self._access = access
        self._notifier = notifier
        self._audit = audit
        self._work = work
        self._clock = clock

    # --- automatic decisions ---------------------------------------------

    def process_entry(
        self, gate_id: str, credential: str, credential_type: CredentialType
    ) -> AccessDecision:
        with self._work.transaction():
            gate = self._get_gate(gate_id)
            refusal = self._check_gate(gate, GateDirection.ENTRY)
            decision = refusal or self._decide_entry(gate, credential, credential_type)
            return self._apply(gate, decision)

    def process_exit(
        self, gate_id: str, credential: str, credential_type: CredentialType
    ) -> AccessDecision:
        with self._work.transaction():
            gate = self._get_gate(gate_id)
            refusal = self._check_gate(gate, GateDirection.EXIT)
            decision = refusal or self._decide_exit(credential, credential_type)
            return self._apply(gate, decision)

    def find_alternative_zone(
        self, credential: AccessCredential, full_zone: ParkingZone
    ) -> ParkingZone | None:
        """The nearest other zone that admits the credential and has a free space."""
        candidates = [
            zone
            for zone in self._zones.find_all()
            if zone.zone_id != full_zone.zone_id
            and credential.accepted_by(zone)
            and not zone.is_full()
        ]
        return min(candidates, key=full_zone.distance_to, default=None)

    # --- security officer actions ----------------------------------------

    def set_manual_mode(self, gate_id: str, officer_id: str, enabled: bool) -> None:
        with self._work.transaction():
            officer = self._access.authorize(officer_id, Permission.OPERATE_GATES)
            gate = self._get_gate(gate_id)
            gate.set_manual_mode(enabled)
            self._gates.save(gate)
            self._audit.record(
                "GATE_OFFLINE" if enabled else "GATE_ONLINE", officer.email, gate.location
            )

    def manual_override(
        self, gate_id: str, officer_id: str, plate: str, reason: str
    ) -> ParkingSession | None:
        """Let a vehicle in or out while the gate is offline (BR11).

        Returns the session that was opened or closed. It is None when a vehicle
        without an open session leaves.
        """
        with self._work.transaction():
            officer = self._access.authorize(officer_id, Permission.OPERATE_GATES)
            plate = normalize_plate(plate)
            reason = require_text(reason, "An override reason")
            gate = self._get_gate(gate_id)
            if gate.is_online:
                raise BusinessRuleError(
                    "The gate is online. Switch it to manual mode before overriding it."
                )
            session = self._sessions.find_open_by_plate(plate)
            if gate.direction is GateDirection.ENTRY:
                if session:
                    raise BusinessRuleError(f"{plate} is already parked on campus.")
                session = self._open_session(
                    gate, plate, self._find_valid_credential(plate), is_manual_override=True
                )
            elif session:
                self._close_session(session)
            self._audit.record(
                "MANUAL_OVERRIDE", officer.email, f"{plate} at {gate.location}: {reason}"
            )
            self._apply(
                gate, AccessDecision(AccessResult.GRANTED, "Opened by security", plate_number=plate)
            )
            return session

    def close_session(self, session_id: str, officer_id: str) -> None:
        """Close the session of a vehicle that left without being recorded."""
        with self._work.transaction():
            officer = self._access.authorize(officer_id, Permission.OPERATE_GATES)
            session = self._sessions.find_by_id(session_id)
            if session is None:
                raise NotFoundError("Parking session not found.")
            self._close_session(session)
            self._audit.record("SESSION_CLOSED", officer.email, session.plate_number)

    def mark_overstays(self, now: datetime) -> int:
        with self._work.transaction():
            overdue = [
                session
                for session in self._sessions.find_open()
                if session.status is SessionStatus.ACTIVE and session.is_past_allowed_time(now)
            ]
            for session in overdue:
                session.mark_overstayed()
                self._sessions.save(session)
                self._notifier.notify_role(
                    UserRole.SECURITY_OFFICER, f"{session.plate_number} has overstayed."
                )
            return len(overdue)

    # --- queries ---------------------------------------------------------

    def get_zone_availability(self) -> list[ParkingZone]:
        return self._zones.find_all()

    def list_gates(self, officer_id: str) -> list[Gate]:
        self._access.authorize(officer_id, Permission.OPERATE_GATES)
        return self._gates.find_all()

    def list_open_sessions(self, officer_id: str) -> list[ParkingSession]:
        self._access.authorize(officer_id, Permission.OPERATE_GATES)
        return self._sessions.find_open()

    def list_recent_events(self, officer_id: str, limit: int = 15) -> list[GateEvent]:
        self._access.authorize(officer_id, Permission.OPERATE_GATES)
        return self._events.find_recent(limit)

    # --- decision rules --------------------------------------------------

    @staticmethod
    def _check_gate(gate: Gate, direction: GateDirection) -> AccessDecision | None:
        if not gate.is_online:
            return AccessDecision(AccessResult.DENIED, "Gate offline - contact security")
        if gate.direction is not direction:
            return AccessDecision(AccessResult.DENIED, f"This is an {gate.direction.label} gate")
        return None

    def _decide_entry(
        self, gate: Gate, value: str, credential_type: CredentialType
    ) -> AccessDecision:
        today = self._clock.today()
        resolver = self._resolvers[credential_type]
        credential = resolver.find_credential(value, today)
        if credential is None:
            plate = resolver.find_plate(value, today)
            return AccessDecision(
                AccessResult.DENIED, "No permit or visitor pass found", plate_number=plate
            )

        plate = credential.plate_number
        zone = self._zones.find_by_id(gate.zone_id)
        refusal = credential.denial_reason(today)
        if refusal is None and self._sessions.find_open_by_plate(plate):
            refusal = "Vehicle is already parked on campus"
        if refusal is None and not credential.accepted_by(zone):
            refusal = self._describe_allowed_zones(credential)
        if refusal:
            return AccessDecision(AccessResult.DENIED, refusal, plate_number=plate)
        if zone.is_full():
            return self._redirect(credential, zone)

        session = self._open_session(gate, plate, credential)
        return AccessDecision(
            AccessResult.GRANTED,
            f"Welcome to {zone.name}",
            plate_number=plate,
            session_id=session.session_id,
        )

    def _decide_exit(self, value: str, credential_type: CredentialType) -> AccessDecision:
        plate = self._resolvers[credential_type].find_plate(value, self._clock.today())
        session = self._sessions.find_open_by_plate(plate) if plate else None
        if session is None:
            return AccessDecision(
                AccessResult.DENIED, "No open session - contact security", plate_number=plate
            )
        self._close_session(session)
        return AccessDecision(
            AccessResult.GRANTED, "Goodbye", plate_number=plate, session_id=session.session_id
        )

    def _redirect(self, credential: AccessCredential, full_zone: ParkingZone) -> AccessDecision:
        alternative = self.find_alternative_zone(credential, full_zone)
        if alternative is None:
            return AccessDecision(
                AccessResult.DENIED,
                f"{full_zone.name} is full and no other zone has space",
                plate_number=credential.plate_number,
            )
        return AccessDecision(
            AccessResult.REDIRECTED,
            f"{full_zone.name} is full. Go to {alternative.name} - "
            f"{alternative.get_available_spaces()} free",
            plate_number=credential.plate_number,
            alternative_zone=alternative.name,
        )

    def _describe_allowed_zones(self, credential: AccessCredential) -> str:
        names = [zone.name for zone in self._zones.find_all() if credential.accepted_by(zone)]
        return f"Not allowed in this zone. Allowed: {', '.join(names) or 'none'}"

    # --- effects ---------------------------------------------------------

    def _open_session(
        self,
        gate: Gate,
        plate: str,
        credential: AccessCredential | None,
        is_manual_override: bool = False,
    ) -> ParkingSession:
        now = self._clock.now()
        session = ParkingSession(
            plate_number=plate,
            zone_id=gate.zone_id,
            gate_id=gate.gate_id,
            entry_time=now,
            allowed_until=credential.allowed_until(now) if credential else next_closing_time(now),
            credential_id=credential.credential_id if credential else None,
            is_manual_override=is_manual_override,
        )
        self._sessions.save(session)
        zone = self._zones.find_by_id(gate.zone_id)
        zone.increment_occupancy()
        self._zones.save(zone)
        if credential:
            credential.record_entry()
            self._credentials.save(credential)
        return session

    def _close_session(self, session: ParkingSession) -> None:
        now = self._clock.now()
        if session.status is SessionStatus.ACTIVE and session.is_past_allowed_time(now):
            session.mark_overstayed()
        has_overstayed = session.status is SessionStatus.OVERSTAYED
        session.close(now)
        self._sessions.save(session)
        zone = self._zones.find_by_id(session.zone_id)
        zone.decrement_occupancy()
        self._zones.save(zone)
        credential = self._credentials.find(session.credential_id)
        if credential:
            credential.record_exit()
            self._credentials.save(credential)
        if has_overstayed:
            self._overstays.record_overstay(session, zone.name)

    def _apply(self, gate: Gate, decision: AccessDecision) -> AccessDecision:
        """Move the barrier, update the display and log the event."""
        if decision.result is AccessResult.GRANTED:
            gate.open_barrier(decision.message)
        else:
            gate.deny_access(decision.message)
        self._gates.save(gate)
        self._events.add(
            GateEvent(
                gate_id=gate.gate_id,
                zone_id=gate.zone_id,
                direction=gate.direction,
                result=decision.result,
                message=decision.message,
                plate_number=decision.plate_number,
                occurred_at=self._clock.now(),
            )
        )
        return decision

    def _find_valid_credential(self, plate: str) -> AccessCredential | None:
        today = self._clock.today()
        resolver = self._resolvers[CredentialType.LICENSE_PLATE]
        credential = resolver.find_credential(plate, today)
        return credential if credential and credential.is_valid(today) else None

    def _get_gate(self, gate_id: str) -> Gate:
        gate = self._gates.find_by_id(gate_id)
        if gate is None:
            raise NotFoundError("Gate not found.")
        return gate
