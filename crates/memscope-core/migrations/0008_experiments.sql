-- Distinguish owner-authorized Journals even when their registered source names repeat.
ALTER TABLE journal_cursor ADD COLUMN identity uuid NOT NULL DEFAULT gen_random_uuid();

-- One immutable approval lives in the control Journal. The treatment Journal
-- retains its own evidence and independently authorized checks.
CREATE TABLE experiments (
    experiment_id uuid PRIMARY KEY,
    approval jsonb NOT NULL,
    approved_by text NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- A verified arm is accepted atomically and cannot replace an earlier binding.
CREATE TABLE experiment_arms (
    experiment_id uuid NOT NULL REFERENCES experiments (experiment_id),
    arm text NOT NULL CHECK (arm IN ('control', 'treatment')),
    verification jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (experiment_id, arm)
);
