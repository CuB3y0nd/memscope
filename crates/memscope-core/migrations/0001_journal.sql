CREATE TABLE journal_cursor (
    singleton boolean PRIMARY KEY CHECK (singleton),
    position bigint NOT NULL CHECK (position >= 0),
    source_id text CHECK (source_id <> '')
);

INSERT INTO journal_cursor (singleton, position) VALUES (true, 0);

CREATE TABLE journal_events (
    position bigint PRIMARY KEY,
    source_id text NOT NULL,
    event_id text NOT NULL,
    observation jsonb NOT NULL,
    observed_version_id text,
    run_id text GENERATED ALWAYS AS (observation #>> '{payload,run_id}') STORED,
    received_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((observed_version_id IS NOT NULL) = (observation #>> '{payload,kind}' = 'mutation')),
    UNIQUE (source_id, event_id)
);

CREATE UNIQUE INDEX journal_run_observation
    ON journal_events (source_id, run_id, (observation #>> '{payload,kind}'))
    WHERE run_id IS NOT NULL;

CREATE TABLE memory_versions (
    source_id text NOT NULL,
    version_id text NOT NULL,
    position bigint NOT NULL UNIQUE REFERENCES journal_events (position),
    native_id text NOT NULL,
    body text NOT NULL,
    PRIMARY KEY (source_id, version_id)
);

CREATE INDEX memory_versions_by_native_id
    ON memory_versions (source_id, native_id, version_id);
