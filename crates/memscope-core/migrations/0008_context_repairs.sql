-- Bind one isolated recall experiment to one exact public Finding.
CREATE TABLE context_repairs (
    experiment_id uuid PRIMARY KEY,
    finding_id text NOT NULL,
    finding_revision bigint NOT NULL,
    request_id text NOT NULL,
    question text NOT NULL,
    original_answer text NOT NULL,
    expected_answer text NOT NULL,
    original_recall jsonb NOT NULL,
    repair_recall jsonb NOT NULL,
    state text NOT NULL CHECK (state IN (
        'awaiting_decision', 'approved', 'declined', 'running', 'complete', 'failed'
    )),
    repaired_answer text,
    detail text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (finding_id, finding_revision, request_id),
    CHECK (octet_length(question) BETWEEN 1 AND 16384),
    CHECK (octet_length(original_answer) BETWEEN 1 AND 16384),
    CHECK (octet_length(expected_answer) BETWEEN 1 AND 16384),
    CHECK (repaired_answer IS NULL OR octet_length(repaired_answer) BETWEEN 1 AND 16384)
);

CREATE TRIGGER notify_context_repair
AFTER INSERT OR UPDATE ON context_repairs FOR EACH ROW EXECUTE FUNCTION notify_finding_change();
