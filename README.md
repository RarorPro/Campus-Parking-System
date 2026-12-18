# Campus Parking Management System (CPMS)

Phase 3 prototype of the Software Engineering course project, Faculty of Computing and
Artificial Intelligence, Cairo University, Fall 2026. Team T4.

CPMS replaces paper permit checks at the campus gates. Members register vehicles and apply for
digital permits, gates decide from a QR code or licence plate, and fines are issued, paid and
appealed online. All 14 functional requirements of Phase 1 are implemented.

![Gate console](docs/screenshots/06-gate-console.png)

## Run it

You need Python 3.11 or newer.

```
python -m venv .venv
.venv\Scripts\activate          (macOS and Linux: source .venv/bin/activate)
pip install -r requirements.txt
python run.py
```

Open <http://127.0.0.1:5000>. The first start creates a demo database in `instance/`. Delete that
folder to start again from the beginning.

Every demo account has the password `parking2026`:

| Account | Role | Try this |
|---|---|---|
| `student@campus.example` | Student | Show the QR permit, pay or appeal a fine, invite a visitor |
| `student2@campus.example` | Student | Register a first vehicle and apply for a permit |
| `staff@campus.example` | Staff | See an application that waits for review |
| `graduate@campus.example` | Former student | Get refused because SIS/HR says "not active" |
| `officer@campus.example` | Security officer | Scan vehicles, open a gate manually, record violations |
| `admin@campus.example` | Administrator | Review permits and appeals, edit zones, read reports and the audit log |

The administrator can move the **demo clock** forward to see fines become overdue and permits
expire without waiting.

### Windows application

`build_exe.bat`, run inside the virtual environment, creates `dist/CPMS.exe`. It runs without Python,
opens the browser at <http://127.0.0.1:5050> and keeps its data in the folder `CPMS data` next to it.

## Test it

```
pip install -r requirements-dev.txt
pytest
```

[tests/test_acceptance.py](tests/test_acceptance.py) automates all 34 acceptance tests of Section 10,
one test function per test ID. The same suite runs on GitHub after every push.
[docs/testing.md](docs/testing.md) has the manual test sheet and the traceability table.

## How the code is organised

| Folder | MVC role | Content |
|---|---|---|
| `cpms/models/` | Model | Domain classes, state transitions and business rules. No SQL, no HTTP |
| `cpms/views/` | View | HTML templates, the routes that read forms, and the JSON API for gates |
| `cpms/controllers/` | Controller | One class per area, named as in the class diagram |
| `cpms/services/` | Used by controllers | External systems (simulated), notifications, audit trail, reports |
| `cpms/repositories/` | Used by controllers | Repository interfaces and their SQLite implementation |
| `cpms/container.py` | - | The only place that decides which concrete classes are used |

[docs/design.md](docs/design.md) explains the refined design, how each SOLID principle is applied and
what changed since Phase 2. The diagram source is
[Refined_Class_Diagram.drawio](docs/diagrams/Refined_Class_Diagram.drawio).

## Connect a gate

Gate controllers call the JSON API. The key is in `instance/secrets.json`, the gate IDs are in the
`gates` table.

```
POST /api/gates/<gate_id>/entry        (or /exit)
X-Gate-Key: <GATE_API_KEY>
Content-Type: application/json

{"type": "LICENSE_PLATE", "credential": "ABC 1234"}
```

The answer contains `result` (`GRANTED`, `DENIED` or `REDIRECTED`), `message`, `plate`, `session_id`
and `alternative_zone`.

## Settings

| Environment variable | Default | Meaning |
|---|---|---|
| `PORT` | `5000` | Port of the web server |
| `CPMS_DEMO` | `1` | Demo data and demo clock. `0` turns both off |
| `CPMS_PUBLIC_URL` | `http://127.0.0.1:5000` | Address used in the links sent to visitors |
| `CPMS_HTTPS` | `0` | `1` sends the login cookie over HTTPS only |

## Limits of the prototype

- SIS/HR, the payment gateway and the e-mail/SMS service are simulated. The Outbox page shows what
  would have been sent.
- `run.py` starts Flask's development server without HTTPS. For real use, run the application behind
  a web server that provides HTTPS and set `CPMS_HTTPS=1`.
- The 99% availability target (NFR3) cannot be shown with a prototype on one computer.
