BEGIN;

CREATE TABLE uk_train_alerts.schema_migrations (
    version INTEGER PRIMARY KEY
);

CREATE TABLE uk_train_alerts.journey_state (
    journey_id TEXT PRIMARY KEY,
    departure_band INTEGER,
    delay_band INTEGER,
    cancellation_notified BOOLEAN NOT NULL DEFAULT FALSE,
    monitoring_stopped BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE uk_train_alerts.application_state (
    name TEXT PRIMARY KEY,
    outage_notified BOOLEAN NOT NULL DEFAULT FALSE
);

INSERT INTO uk_train_alerts.schema_migrations (version) VALUES (1);

COMMIT;
