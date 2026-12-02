-- Studio RB — esquema do banco de dados (SQLite, modo WAL)
-- Valores monetários sempre em centavos (INTEGER). Datas 'YYYY-MM-DD', horas 'HH:MM'.

CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT NOT NULL,
    session_version INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL,
    last_login_at   TEXT
);

CREATE TABLE IF NOT EXISTS password_resets (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at REAL NOT NULL,
    used_at    TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id      INTEGER PRIMARY KEY,
    email   TEXT NOT NULL,
    ip      TEXT,
    success INTEGER NOT NULL,
    at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_login_attempts ON login_attempts(email, ip, at);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clients (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    phone      TEXT NOT NULL,          -- somente dígitos
    email      TEXT,
    notes      TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_clients_phone_name ON clients(phone, lower(name));

CREATE TABLE IF NOT EXISTS procedures (
    id                       INTEGER PRIMARY KEY,
    name                     TEXT NOT NULL,
    description              TEXT,
    image_path               TEXT,
    price_cents              INTEGER NOT NULL CHECK (price_cents >= 0),
    maintenance_price_cents  INTEGER CHECK (maintenance_price_cents IS NULL OR maintenance_price_cents >= 0),
    duration_min             INTEGER NOT NULL CHECK (duration_min > 0),
    maintenance_duration_min INTEGER CHECK (maintenance_duration_min IS NULL OR maintenance_duration_min > 0),
    active                   INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    deleted_at               TEXT,     -- exclusão lógica quando há histórico
    created_at               TEXT NOT NULL,
    updated_at               TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS appointments (
    id             INTEGER PRIMARY KEY,
    client_id      INTEGER NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
    procedure_id   INTEGER NOT NULL REFERENCES procedures(id) ON DELETE RESTRICT,
    procedure_name TEXT NOT NULL,                       -- cópia do nome no momento do agendamento
    kind           TEXT NOT NULL DEFAULT 'procedure' CHECK (kind IN ('procedure', 'maintenance')),
    scheduled_date TEXT NOT NULL,
    scheduled_time TEXT NOT NULL,
    duration_min   INTEGER NOT NULL CHECK (duration_min > 0),
    price_cents    INTEGER NOT NULL CHECK (price_cents >= 0),  -- valor combinado (cópia, não muda com o cadastro)
    status         TEXT NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'confirmed', 'completed', 'cancelled')),
    notes          TEXT,
    completed_at   TEXT,
    completed_date TEXT,                                -- data de conclusão (America/Sao_Paulo): base do financeiro
    received_cents INTEGER CHECK (received_cents IS NULL OR received_cents >= 0),
    cancelled_at   TEXT,
    cancel_reason  TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    -- Somente atendimentos concluídos possuem dados de conclusão/valor recebido.
    CHECK (
        (status = 'completed' AND completed_at IS NOT NULL AND completed_date IS NOT NULL AND received_cents IS NOT NULL)
        OR
        (status <> 'completed' AND completed_at IS NULL AND completed_date IS NULL AND received_cents IS NULL)
    )
);
CREATE INDEX IF NOT EXISTS ix_appt_date      ON appointments(scheduled_date, scheduled_time);
CREATE INDEX IF NOT EXISTS ix_appt_status    ON appointments(status);
CREATE INDEX IF NOT EXISTS ix_appt_completed ON appointments(completed_date) WHERE status = 'completed';
CREATE INDEX IF NOT EXISTS ix_appt_client    ON appointments(client_id);
CREATE INDEX IF NOT EXISTS ix_appt_procedure ON appointments(procedure_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY,
    entity    TEXT NOT NULL,          -- appointment | procedure | client | account | settings
    entity_id INTEGER,
    action    TEXT NOT NULL,
    details   TEXT,                   -- JSON
    user_id   INTEGER,
    at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_entity ON audit_log(entity, entity_id);
CREATE INDEX IF NOT EXISTS ix_audit_at     ON audit_log(at);

CREATE TABLE IF NOT EXISTS uploaded_files (
    name       TEXT PRIMARY KEY,
    mime       TEXT NOT NULL,
    data       BLOB NOT NULL,
    created_at TEXT NOT NULL
);
