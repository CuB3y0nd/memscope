-- An authorized task read selects only reports explicitly naming its run and session.
CREATE INDEX journal_capture_gaps_by_run
    ON journal_capture_gaps (source_id, (report ->> 'run_id'), (report ->> 'session_id'), position DESC);
