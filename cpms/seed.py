"""Demo data: the accounts of the directory, four zones and a few records."""
from .container import Container
from .models import Gate, GateDirection, ParkingZone, PermitType, ViolationType

STUDENT = "student@campus.example"
STAFF = "staff@campus.example"
OFFICER = "officer@campus.example"
ADMIN = "admin@campus.example"

_ZONES = [
    ParkingZone("Zone A", 100, {PermitType.STUDENT_SEMESTER}, position=(0, 0)),
    ParkingZone("Zone B", 60, set(PermitType), position=(250, 80)),
    ParkingZone("Zone C", 40, {PermitType.STAFF_ANNUAL}, position=(120, 300)),
    ParkingZone("Zone V", 20, set(), is_visitor_zone=True, position=(400, 40)),
]
_FINES = {
    ViolationType.NO_VALID_PERMIT: 300.0,
    ViolationType.WRONG_ZONE: 200.0,
    ViolationType.DOUBLE_PARKING: 250.0,
    ViolationType.OVERSTAY: 150.0,
}


def seed_demo_data(cpms: Container) -> None:
    """Fill an empty database; does nothing if it already has zones."""
    if cpms.zones.find_all():
        return
    with cpms.database.transaction():
        users = {
            record.email: cpms.auth.get_or_create_user(record)
            for record in cpms.directory.list_records()
        }
        for zone in _ZONES:
            cpms.zones.save(zone)
            for direction in GateDirection:
                cpms.gate_repository.save(
                    Gate(zone.zone_id, f"{zone.name} - {direction.label}", direction)
                )
        for violation_type, amount in _FINES.items():
            cpms.schedule.set_amount(violation_type, amount)

        student, staff = users[STUDENT].user_id, users[STAFF].user_id
        officer, admin = users[OFFICER].user_id, users[ADMIN].user_id
        registration = cpms.registration

        car = registration.register_vehicle(student, "ABC 1234", "Hyundai", "Elantra", "White")
        permit = registration.apply_for_permit(student, car.vehicle_id)
        registration.review_application(permit.permit_id, admin, approved=True)

        car = registration.register_vehicle(staff, "XYZ 987", "Skoda", "Octavia", "Grey")
        registration.apply_for_permit(staff, car.vehicle_id)

        cpms.enforcement.record_violation(
            officer, "ABC 1234", ViolationType.WRONG_ZONE, "Zone C, row 2"
        )
