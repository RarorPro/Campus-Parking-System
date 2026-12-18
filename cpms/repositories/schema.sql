-- CPMS database schema (SQLite). Dates and times are stored as ISO-8601 text.

CREATE TABLE IF NOT EXISTS users (
    user_id       TEXT PRIMARY KEY,
    role          TEXT NOT NULL,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    phone         TEXT NOT NULL,
    contact_email TEXT NOT NULL,
    university_id TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id   TEXT PRIMARY KEY,
    owner_id     TEXT NOT NULL REFERENCES users (user_id),
    plate_number TEXT NOT NULL,
    make         TEXT NOT NULL,
    model        TEXT NOT NULL,
    color        TEXT NOT NULL,
    is_active    INTEGER NOT NULL
);
-- BR1: a plate may be active for only one vehicle record.
CREATE UNIQUE INDEX IF NOT EXISTS one_active_vehicle_per_plate
    ON vehicles (plate_number) WHERE is_active = 1;

CREATE TABLE IF NOT EXISTS permits (
    permit_id        TEXT PRIMARY KEY,
    vehicle_id       TEXT NOT NULL REFERENCES vehicles (vehicle_id),
    type             TEXT NOT NULL,
    status           TEXT NOT NULL,
    application_date TEXT NOT NULL,
    start_date       TEXT,
    expiry_date      TEXT,
    qr_code          TEXT UNIQUE,
    decision_reason  TEXT,
    suspension_cause TEXT,
    is_reminder_sent INTEGER NOT NULL
);
-- BR2: at most one pending, active or suspended permit per vehicle.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_permit_per_vehicle
    ON permits (vehicle_id) WHERE status IN ('PENDING', 'ACTIVE', 'SUSPENDED');

CREATE VIEW IF NOT EXISTS permit_details AS
    SELECT permits.*, permits.rowid AS sequence, vehicles.plate_number, vehicles.owner_id
    FROM permits JOIN vehicles USING (vehicle_id);

CREATE TABLE IF NOT EXISTS visitors (
    visitor_id   TEXT PRIMARY KEY,
    full_name    TEXT NOT NULL,
    phone        TEXT NOT NULL,
    plate_number TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS visitor_passes (
    pass_id    TEXT PRIMARY KEY,
    host_id    TEXT NOT NULL REFERENCES users (user_id),
    visitor_id TEXT NOT NULL REFERENCES visitors (visitor_id),
    visit_date TEXT NOT NULL,
    purpose    TEXT NOT NULL,
    qr_code    TEXT NOT NULL UNIQUE,
    status     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS passes_by_host ON visitor_passes (host_id, visit_date);

CREATE TABLE IF NOT EXISTS zones (
    zone_id              TEXT PRIMARY KEY,
    name                 TEXT NOT NULL UNIQUE COLLATE NOCASE,
    capacity             INTEGER NOT NULL CHECK (capacity > 0),
    occupied_count       INTEGER NOT NULL CHECK (occupied_count >= 0),
    allowed_permit_types TEXT NOT NULL,
    is_visitor_zone      INTEGER NOT NULL,
    position_x           REAL NOT NULL,
    position_y           REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS gates (
    gate_id         TEXT PRIMARY KEY,
    zone_id         TEXT NOT NULL REFERENCES zones (zone_id),
    location        TEXT NOT NULL,
    direction       TEXT NOT NULL,
    is_online       INTEGER NOT NULL,
    is_barrier_open INTEGER NOT NULL,
    display_text    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id         TEXT PRIMARY KEY,
    plate_number       TEXT NOT NULL,
    zone_id            TEXT NOT NULL REFERENCES zones (zone_id),
    gate_id            TEXT NOT NULL REFERENCES gates (gate_id),
    entry_time         TEXT NOT NULL,
    allowed_until      TEXT NOT NULL,
    exit_time          TEXT,
    credential_id      TEXT,
    is_manual_override INTEGER NOT NULL,
    status             TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_session_per_plate
    ON sessions (plate_number) WHERE status <> 'CLOSED';
CREATE INDEX IF NOT EXISTS sessions_by_entry ON sessions (entry_time);

CREATE TABLE IF NOT EXISTS gate_events (
    event_id     TEXT PRIMARY KEY,
    gate_id      TEXT NOT NULL REFERENCES gates (gate_id),
    zone_id      TEXT NOT NULL REFERENCES zones (zone_id),
    direction    TEXT NOT NULL,
    result       TEXT NOT NULL,
    message      TEXT NOT NULL,
    plate_number TEXT,
    occurred_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS gate_events_by_time ON gate_events (occurred_at);

CREATE TABLE IF NOT EXISTS violations (
    violation_id    TEXT PRIMARY KEY,
    plate_number    TEXT NOT NULL,
    type            TEXT NOT NULL,
    location        TEXT NOT NULL,
    recorded_at     TEXT NOT NULL,
    recorded_by     TEXT NOT NULL,
    evidence_photo  TEXT,
    needs_follow_up INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS fines (
    fine_id       TEXT PRIMARY KEY,
    violation_id  TEXT NOT NULL UNIQUE REFERENCES violations (violation_id),
    member_id     TEXT NOT NULL REFERENCES users (user_id),
    amount        REAL NOT NULL CHECK (amount > 0),
    issue_date    TEXT NOT NULL,
    due_date      TEXT NOT NULL,
    status        TEXT NOT NULL,
    appeal_reason TEXT
);
CREATE INDEX IF NOT EXISTS fines_by_member ON fines (member_id);

-- BR12: there is deliberately no column for card or bank details.
CREATE TABLE IF NOT EXISTS payments (
    payment_id      TEXT PRIMARY KEY,
    fine_id         TEXT NOT NULL REFERENCES fines (fine_id),
    amount          REAL NOT NULL,
    paid_at         TEXT,
    transaction_ref TEXT,
    status          TEXT NOT NULL,
    failure_reason  TEXT
);

CREATE TABLE IF NOT EXISTS fine_schedule (
    violation_type TEXT PRIMARY KEY,
    amount         REAL NOT NULL CHECK (amount > 0)
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL REFERENCES users (user_id),
    message         TEXT NOT NULL,
    sent_at         TEXT NOT NULL,
    is_read         INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS notifications_by_user ON notifications (user_id, sent_at);

CREATE TABLE IF NOT EXISTS deliveries (
    delivery_id  TEXT PRIMARY KEY,
    recipient    TEXT NOT NULL,
    channel      TEXT NOT NULL,
    message      TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    is_delivered INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    sequence      INTEGER PRIMARY KEY,
    action        TEXT NOT NULL,
    performed_by  TEXT NOT NULL,
    timestamp     TEXT NOT NULL,
    details       TEXT NOT NULL,
    previous_hash TEXT NOT NULL,
    entry_hash    TEXT NOT NULL
);
-- NFR5: the audit log is append-only, even for someone using SQL through the application.
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit log is append-only');
END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit log is append-only');
END;

CREATE TABLE IF NOT EXISTS settings (
    name  TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
