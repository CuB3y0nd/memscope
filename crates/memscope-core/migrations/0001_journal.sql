CREATE TABLE journal_cursor (
    singleton boolean PRIMARY KEY CHECK (singleton),
    position bigint NOT NULL CHECK (position >= 0)
);

INSERT INTO journal_cursor (singleton, position) VALUES (true, 0);

CREATE TABLE journal_sources (
    kind text PRIMARY KEY CHECK (kind IN ('backend', 'execution')),
    source_id text NOT NULL UNIQUE CHECK (source_id <> '')
);

CREATE TABLE journal_events (
    position bigint PRIMARY KEY,
    source_id text NOT NULL REFERENCES journal_sources (source_id),
    event_id text NOT NULL,
    observation jsonb NOT NULL,
    observed_version_id text,
    run_id text GENERATED ALWAYS AS (observation #>> '{payload,run_id}') STORED,
    operation_id text GENERATED ALWAYS AS (observation ->> 'operation_id') STORED,
    received_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((observed_version_id IS NOT NULL) = (
        observation #>> '{payload,kind}' = 'state_observed'
        OR (observation #>> '{payload,kind}' = 'mutation'
            AND COALESCE(observation #>> '{payload,change}', 'write') = 'write')
    )),
    UNIQUE (source_id, event_id)
);

CREATE UNIQUE INDEX journal_run_observation
    ON journal_events (source_id, run_id, (observation #>> '{payload,kind}'))
    WHERE observation #>> '{payload,kind}' IN ('task_started', 'context_use', 'task_result');

CREATE UNIQUE INDEX journal_operation
    ON journal_events (source_id, operation_id)
    WHERE observation #>> '{payload,kind}' = 'operation';

CREATE INDEX journal_operation_writes
    ON journal_events (source_id, operation_id, position)
    WHERE observed_version_id IS NOT NULL AND operation_id IS NOT NULL;

CREATE INDEX journal_deletions_by_identity
    ON journal_events (source_id, (observation #>> '{payload,native_id}'), position DESC)
    WHERE observation #>> '{payload,kind}' = 'mutation'
      AND observation #>> '{payload,change}' = 'delete';

CREATE INDEX journal_state_by_identity
    ON journal_events (source_id, (observation #>> '{payload,native_id}'), position)
    WHERE observation #>> '{payload,kind}' IN ('mutation', 'state_observed');

CREATE INDEX journal_capture_gaps
    ON journal_events (source_id, position)
    WHERE observation #>> '{payload,kind}' = 'capture_gap';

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
