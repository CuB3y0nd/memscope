-- For coverage status, skip acknowledgement-only reports even when their history is long.
CREATE INDEX journal_definite_capture_gaps_by_run
    ON journal_capture_gaps (source_id, (report ->> 'run_id'), (report ->> 'session_id'), position)
    WHERE definite;
