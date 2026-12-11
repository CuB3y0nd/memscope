-- Check whether a run had any observation at the requested Journal position.
CREATE INDEX journal_run_observations_by_position
    ON journal_events (run_id, position) WHERE run_id IS NOT NULL;
