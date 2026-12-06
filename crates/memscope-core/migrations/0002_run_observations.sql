ALTER TABLE journal_events
    ADD COLUMN run_id text GENERATED ALWAYS AS (observation #>> '{payload,run_id}') STORED;

CREATE UNIQUE INDEX journal_run_observation
    ON journal_events (source_id, run_id, (observation #>> '{payload,kind}'))
    WHERE run_id IS NOT NULL;
