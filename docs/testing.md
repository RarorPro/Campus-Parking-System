# Testing

## 1. Automated tests

Run `pytest`. All 185 tests pass and cover 98% of the application code, counting branches.

| File | Tests | Covers |
|---|---|---|
| `tests/test_acceptance.py` | 34 | The acceptance test plan of Section 10, one test per ID |
| `tests/test_models.py` | 76 | Domain classes, every permit transition of the state diagram, dates and plates |
| `tests/test_controllers.py` | 46 | Rules and failures beyond the plan: parallel entries, rollback, tampering |
| `tests/test_web.py` | 29 | Pages, forms, permissions, CSRF and the gate API |

To check that the tests can fail, 12 faults were put into the code one at a time, such as a limit of 3
vehicles instead of 2. The tests caught all 12.

### Traceability

The number in a test name is the test ID: AT15 is `test_at15_valid_permit_enters_within_two_seconds`.

| Requirement | Acceptance tests | Main code |
|---|---|---|
| FR1 Authentication and roles | AT1, AT2, AT3 | `AuthController`, `AccessPolicy` |
| FR2 Vehicle registration | AT4, AT5, AT6 | `RegistrationController`, `Vehicle` |
| FR3 Permit application | AT7, AT8, AT9 | `RegistrationController` |
| FR4 Review and digital permit | AT10, AT11 | `RegistrationController`, `ParkingPermit` |
| FR5 Permit lifecycle | AT12, AT13, AT14 | `ParkingPermit`, `PermitStandingPolicy` |
| FR6 Gate entry | AT15, AT16, AT17 | `GateAccessController` |
| FR7 Gate exit | AT18, AT19 | `GateAccessController`, `ParkingSession` |
| FR8 Availability and redirection | AT20, AT21 | `GateAccessController`, `ParkingZone` |
| FR9 Visitor passes | AT22, AT23, AT24 | `VisitorController`, `VisitorPass` |
| FR10 Violations and fines | AT25, AT26 | `EnforcementController`, `Violation` |
| FR11 Online payment | AT27, AT28 | `EnforcementController`, `Payment` |
| FR12 Appeals | AT29, AT30 | `EnforcementController`, `Fine` |
| FR13 Override and audit log | AT31, AT32 | `GateAccessController`, `AuditTrail` |
| FR14 Administration and reports | AT33, AT34 | `AdministrationController`, `ReportController` |

NFR1 is tested with 200 gate events, NFR2 and NFR5 with the security and audit tests, and NFR4 on a
phone-sized screen (MT17). NFR3 (99% availability) needs a real deployment and is not tested.

## 2. Manual test sheet

Delete the `instance/` folder, start the application and follow the cases in order, because later cases
use data from earlier ones. Account names are short for `...@campus.example`; the password is
`parking2026`.

The "Result" column is from 18 December 2026, when a script performed these steps in Chrome on Windows 10
against the running application. "Checked by" is for the team member who repeats the case by hand.

| ID | Req. | Steps | Expected | Result | Checked by |
|---|---|---|---|---|---|
| MT01 | FR1 | Log in as `student` | Menu shows My parking, Visitors, Fines and Free spaces only | Pass | |
| MT02 | FR1 | Log in as `student` with a wrong password. Log in correctly and open `/admin/zones` | "Wrong e-mail or password." Then "Not authorised" | Pass | |
| MT03 | FR2 | As `student2`, register plate `12#`, then correct it to `kia 555` | First refused with the other fields kept. Then "KIA 555 registered" | Pass | |
| MT04 | FR3 | Select "Apply for a permit" | Application ID shown, status Pending | Pass | |
| MT05 | FR4 | As `admin`, reject KIA 555 without a reason, then approve it | "A rejection reason is required." Then "Decision saved" | Pass | |
| MT06 | FR4 | As `student2`, select "Show QR code" | QR code, status Active, valid until the end of the semester | Pass | |
| MT07 | FR6 | As `officer`, scan the QR text at Zone A - Entry. Scan KIA 555 at Zone B - Entry. Scan ABC 1234 at Zone C - Entry | Granted. Denied, already parked. Denied, with Zone A and Zone B listed as allowed | Pass | |
| MT08 | FR7, FR8 | Open Free spaces in a second tab. Scan KIA 555 at Zone A - Exit, twice | The tab changes from 99 to 100 without reloading. The second scan is denied, "contact security" | Pass | |
| MT09 | FR8, FR14 | As `admin`, set the capacity of Zone A to 1. As `officer`, scan ABC 1234, then KIA 555 at Zone A - Entry | Granted. Then "Zone A is full. Go to Zone B - 60 free" | Pass | |
| MT10 | FR9 | As `student`, invite a visitor with plate VIS 77 for today. Open the pass without logging in. As `officer`, scan its code at Zone V - Entry, then Exit, then Entry | Pass page opens. Granted, granted, denied because already used | Pass | |
| MT11 | FR10 | As `officer`, record double parking for KIA 555 with a photo. Record a violation for ZZZ 999 twice | Fine issued. Unknown plate flagged for follow-up. The repeat asks for confirmation | Pass | |
| MT12 | FR11 | As `student2`, open the fine. Pay with the declined card, then the approved one | "Payment failed", still Unpaid. Then Paid, with a receipt | Pass | |
| MT13 | FR12 | As `student`, appeal the fine. As `admin`, reject the appeal | Under appeal, then Unpaid | Pass | |
| MT14 | FR5 | As `admin`, move the clock 15 days. As `student`, open My parking, then pay the fine | Fine Overdue and permit Suspended. After payment the permit is Active | Pass | |
| MT15 | FR13 | As `officer`, switch Zone B - Entry to manual mode. Open the barrier without, then with a reason | Refused without a reason. Then opened, session marked Manual override | Pass | |
| MT16 | FR13, FR14 | As `admin`, open the audit log, then Reports, and download the CSV | Log verified, override listed, no edit or delete buttons. CSV downloads | Pass | |
| MT17 | NFR4 | Open the pages of all roles on a 390 px wide phone screen | No page scrolls sideways | Pass | |

## 3. Screenshots

| | |
|---|---|
| ![Student page](screenshots/03-student-dashboard.png) My parking (MT01) | ![Permit review](screenshots/04-admin-permits.png) Permit review (MT05) |
| ![QR permit](screenshots/05-permit-qr.png) QR permit (MT06) | ![Full zone](screenshots/08-zones.png) A full zone (MT09) |
| ![Fine](screenshots/12-fine.png) Paying or appealing a fine (MT12) | ![Suspended permit](screenshots/15-suspended.png) Permit suspended by an overdue fine (MT14) |
| ![Override](screenshots/16-override.png) Manual override (MT15) | ![Audit log](screenshots/17-audit-log.png) Audit log (MT16) |
