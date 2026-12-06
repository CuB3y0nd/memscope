CREATE TABLE journal_cursor (
    singleton boolean PRIMARY KEY CHECK (singleton),
    position bigint NOT NULL CHECK (position >= 0)
);

INSERT INTO journal_cursor (singleton, position) VALUES (true, 0);

CREATE TABLE journal_events (
    position bigint PRIMARY KEY,
    source_id text NOT NULL,
    event_id text NOT NULL,
    observation jsonb NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, event_id)
);

CREATE TABLE memory_versions (
    source_id text NOT NULL,
    version_id text NOT NULL,
    position bigint NOT NULL UNIQUE REFERENCES journal_events (position),
    native_id text NOT NULL,
    body text NOT NULL,
    PRIMARY KEY (source_id, version_id)
);
