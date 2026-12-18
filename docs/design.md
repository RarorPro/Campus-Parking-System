# Refined design

This document describes how the Phase 2 design was refined for the prototype, and why.

## 1. Refined class diagram

The diagrams were generated from the source code, so names, attributes and operations match it.
Python naming is used: `processEntry` in Phase 2 is `process_entry` here. The editable source is
[Refined_Class_Diagram.drawio](diagrams/Refined_Class_Diagram.drawio) (three pages).

### Model

![Domain model](diagrams/refined-1-model.png)

### Controllers and services

![Controllers and services](diagrams/refined-2-controllers.png)

### Persistence

![Persistence](diagrams/refined-3-persistence.png)

## 2. MVC

A request passes through the layers in one direction:

1. **View.** A route in `cpms/views/` reads the form and calls one controller method. It contains no
   business rules.
2. **Controller.** A class in `cpms/controllers/` checks the permission, loads objects, asks them to act
   and saves them, all in one transaction.
3. **Model.** A class in `cpms/models/` enforces its own rules and state transitions. It does not import
   Flask or SQLite, so it can be tested alone.
4. **View.** A template in `cpms/views/templates/` shows the result.

The HTML pages and the gate API call the same controllers, so a rule is never written twice.

## 3. Object-oriented principles

| Principle | Where to see it |
|---|---|
| Encapsulation | Attributes are private and readable through properties. A permit's status changes only through `approve()`, `suspend()`, `revoke()` and so on, and each method checks the state diagram first ([permit.py](../cpms/models/permit.py)) |
| Inheritance | `User` > `UniversityMember` > `Student`, `StaffMember`. `AccessCredential` > `ParkingPermit`, `VisitorPass`. `Report` > three reports |
| Polymorphism | `calculate_permit_expiry()` gives a semester or a year depending on the member. The gate calls `denial_reason()` and `accepted_by()` without knowing whether it holds a permit or a visitor pass |
| Abstraction | `User`, `UniversityMember`, `AccessCredential`, `CredentialResolver`, `Report` and every interface are abstract and cannot be created |

## 4. SOLID

### Single responsibility

| Phase 2 | Phase 3 | Reason |
|---|---|---|
| `User.login()` and `User.passwordHash` | `AuthController` and `IAuthenticator` | FR1 verifies passwords against SIS/HR, so CPMS does not need to store them |
| `ParkingRepository` with all queries and `logAction()` | One repository per entity, and `AuditTrail` | Storing data and proving that nobody changed the log are different jobs |
| Zones, fine schedule and reports had no controller | `AdministrationController`, `ReportController` | FR14 was missing from the Phase 2 controllers |
| Date-based rules spread over the controllers | `MaintenanceController` runs them once a day | One place decides when the daily job runs; each controller still owns its own rule |
| Link between fines and permits not assigned | `PermitStandingPolicy` | Suspending for an overdue fine and lifting it after payment (BR4) belong together |

### Open/closed

- A new kind of credential, such as a staff ID card, is a new subclass of `AccessCredential` and one
  entry in `CredentialStore`. The entry and exit logic does not change.
- A new way to identify a vehicle is a new `CredentialResolver`.
- A new report is a new `Report` subclass. CSV export and the web page work without changes.

### Liskov substitution

`GateAccessController` treats every `AccessCredential` the same. A permit can be used many times, so its
`record_entry()` does nothing, while a visitor pass becomes ENTERED. Neither breaks what the caller
expects. The tests also replace the real external systems with test versions and all behaviour holds.

### Interface segregation

- `ParkingRepository` became 16 small interfaces. `VisitorController` sees users and passes, and cannot
  touch fines.
- `IUniversityDirectory` is split: login uses `IAuthenticator`, permit applications use
  `IMembershipDirectory`.
- The gate needs one thing from enforcement, so it depends on `IOverstayRecorder` and not on the whole
  `EnforcementController`.

### Dependency inversion

Controllers receive interfaces through their constructors. Concrete classes are chosen only in
[container.py](../cpms/container.py). Connecting a real payment gateway means writing one class that
implements `IPaymentGateway` and changing one line there.

## 5. Conflicts between the documents, and our decisions

Where two parts of Phases 1 and 2 disagree, the functional requirements and business rules win, because
the acceptance tests were written from them.

| Conflict | Decision |
|---|---|
| SD1 and UC-02 issue an active permit immediately. FR4, the permit state diagram and AT10 need an administrator's approval | Approval is required |
| UC-02 lets the user choose a zone and a duration. FR3 derives the permit type from the role | The role decides. The zones that accept the type are set by the administrator |
| UC-03 allows a visitor without a vehicle. FR9 requires a plate | A plate is required, because the pass opens a parking gate |
| UC-01 saves a vehicle as "Pending Verification" when SIS/HR is down. The class diagram only has active and inactive | Nothing is saved and the member is asked to try again later |
| SD4 calculates the fine from the owner's history. FR10 uses the fine schedule | The schedule is used |
| UC-05 lets the administrator issue violations. FR10 names only security officers | Both may do it |
| The class diagram gives each violation exactly one fine. FR10 stores unknown plates without a fine | The multiplicity is now 0..1 |

Removed from the class diagram because no requirement uses them: `SecurityOfficer.isOnDuty()`,
`assignedGateId` and `badgeNumber`, `ParkingAdministrator.adminLevel`, the profile fields of `Student` and
`StaffMember`, and `IPaymentGateway.refund()`.

## 6. Rules added in Phase 3

These details were open. They are assumptions of the team and can be changed in one place each.

- Semesters end on 31 January, 30 June and 31 August.
- A plate has 2-4 letters and 1-4 digits. Arabic letters and digits are accepted.
- A vehicle that is already parked on campus cannot enter again.
- A vehicle overstays after 23:00, or after midnight for a visitor. The violation is recorded when the
  session is closed.
- A payment lifts only suspensions caused by fines. A suspension by an administrator stays.
- "Nearest zone" uses the map position that the administrator enters for each zone.
- A cancelled visitor pass does not count towards the limit of 3 per day.

## 7. Data and security

- **Transactions.** Each operation is saved completely or not at all. Gate decisions run one at a time,
  so two gates cannot give away the same last space. A test sends ten cars at once to three free spaces.
- **Rules in the database.** Unique indexes back up BR1 (one active vehicle per plate), BR2 (one open permit
  per vehicle) and one open session per plate.
- **Audit log.** Database triggers block changes and deletions. Each entry also contains the hash of the
  previous one, so a change made directly in the file is detected and shown on the audit page. Removing
  the newest entries is the one change the hashes alone cannot reveal.
- **Access.** Permissions are checked in the routes and again in the controllers. Members can open only
  their own vehicles, permits, passes and fines.
- **Web.** Forms carry a CSRF token, output is escaped, and SQL uses parameters. Evidence photos are
  checked by content, stored under random names and shown only to people involved.
- **Passwords and cards.** The simulated directory stores salted scrypt hashes. The database has no column
  for card data (BR12).
