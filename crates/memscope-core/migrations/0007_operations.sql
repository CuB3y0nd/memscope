-- A budget edits prospective dispatch only. Old receipts and shared spend
-- survive an edit, so changing a setting cannot reset the allowance.
CREATE TABLE review_budgets (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    allow_credits boolean NOT NULL,
    credit_limit numeric(16, 6) NOT NULL CHECK (credit_limit >= 0),
    unpriced_call_limit integer NOT NULL DEFAULT 0
        CHECK (unpriced_call_limit BETWEEN 0 AND 64),
    deadline_seconds integer NOT NULL CHECK (deadline_seconds BETWEEN 1 AND 900),
    analyst jsonb NOT NULL,
    reviewer jsonb NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (NOT allow_credits OR credit_limit > 0)
);
INSERT INTO review_budgets (
    allow_credits, credit_limit, unpriced_call_limit, deadline_seconds, analyst, reviewer
)
VALUES (false, 0, 0, 180,
        '{"model":"gpt-6.1-terra","reasoning":"medium"}',
        '{"model":"gpt-6.1-terra","reasoning":"medium"}');

-- Only a local owner can opt an exact public check into estimated dispatch.
-- A replacement rule must be enrolled again. Editing the budget grants no scope.
CREATE TABLE review_enrollments (
    approval_id text PRIMARY KEY REFERENCES check_bindings,
    enrolled_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE VIEW enabled_reviews AS
SELECT b.approval_id
FROM review_enrollments g JOIN check_bindings b USING (approval_id)
WHERE NOT b.private AND b.revoked_at IS NULL AND b.superseded_through IS NULL
  AND b.continuous_through IS NOT NULL AND b.registered_check IN ('source_fidelity', 'state_transition');

-- One owner-issued identity per actual attempt. Cumulative interim counters
-- are replaced, never added, and each terminal receipt is immutable.
CREATE TABLE work_receipts (
    attempt_id uuid PRIMARY KEY,
    subject jsonb NOT NULL,
    provider text NOT NULL CHECK (provider IN ('codex', 'kimi', 'local')),
    model text NOT NULL,
    receipt jsonb NOT NULL,
    final boolean NOT NULL,
    reserved_revision bigint REFERENCES review_budgets,
    dispatched_at timestamptz,
    CHECK (dispatched_at IS NULL OR reserved_revision IS NOT NULL),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
-- Each job and comparison has one reservation. Planning permits one revision
-- after a completed independent rejection. A missing receipt holds the seat.
CREATE TABLE reserved_work (
    purpose text NOT NULL,
    identity text NOT NULL,
    round smallint CHECK (round = 1 OR (round = 2 AND purpose IN ('investigation', 'probe_review', 'verification'))
        OR (round = 3 AND purpose IN ('investigation', 'probe_review'))),
    attempt_id uuid NOT NULL REFERENCES work_receipts,
    PRIMARY KEY (purpose, identity, round)
);

-- Only the owner can attest an independent task review. Keep the criteria
-- private. The exact tested state set can vary on a repair revision, while
-- the independently reviewed anchor and both behavior criteria stay frozen.
CREATE TABLE finding_task_reviews (
    finding_revision bigint,
    round smallint,
    attempt_id uuid NOT NULL UNIQUE REFERENCES work_receipts,
    criteria_digest bytea CHECK (octet_length(criteria_digest) = 32),
    fixed_criteria_digest bytea CHECK (octet_length(fixed_criteria_digest) = 32),
    rejected jsonb,
    feedback text,
    PRIMARY KEY (finding_revision, round),
    FOREIGN KEY (finding_revision, round) REFERENCES finding_proposals ON DELETE CASCADE,
    CHECK ((criteria_digest IS NOT NULL) <> (rejected IS NOT NULL)),
    CHECK ((fixed_criteria_digest IS NOT NULL) = (criteria_digest IS NOT NULL)),
    CHECK (feedback IS NULL OR (rejected IS NOT NULL AND octet_length(feedback) BETWEEN 1 AND 512))
);

CREATE TRIGGER notify_finding_trial
AFTER INSERT OR UPDATE ON finding_task_reviews FOR EACH ROW EXECUTE FUNCTION notify_finding_change();

-- Task review remains immutable while candidates and physically independent
-- runs acquire their own identities. At most three executions can be admitted.
CREATE TABLE finding_experiment_attempts (
    finding_revision bigint NOT NULL,
    round smallint NOT NULL,
    execution smallint NOT NULL CHECK (execution BETWEEN 1 AND 3),
    experiment_id uuid PRIMARY KEY,
    control_journal uuid NOT NULL UNIQUE,
    treatment_journal uuid NOT NULL UNIQUE,
    frozen bytea NOT NULL CHECK (octet_length(frozen) = 32),
    stops jsonb,
    evidence jsonb,
    state_gap jsonb,
    repair_feedback jsonb,
    verified_arms jsonb,
    revisable boolean NOT NULL DEFAULT false,
    FOREIGN KEY (finding_revision, round) REFERENCES finding_proposals,
    UNIQUE (finding_revision, execution),
    CHECK (NOT revisable OR (stops IS NOT NULL AND repair_feedback IS NOT NULL))
);

CREATE TRIGGER notify_finding_experiment_attempt
AFTER INSERT OR UPDATE ON finding_experiment_attempts
FOR EACH ROW EXECUTE FUNCTION notify_finding_change();

-- Receipt identity, not a job name or text match, determines the visible stage.
CREATE VIEW finding_turns AS
SELECT w.identity, w.purpose, w.round, r.dispatched_at, r.receipt ->> 'outcome' AS outcome,
       r.receipt -> 'abstention' AS abstention
FROM reserved_work w JOIN work_receipts r USING (attempt_id)
WHERE w.purpose IN ('investigation', 'probe_review', 'verification');

CREATE INDEX work_receipts_incomplete ON work_receipts (provider) WHERE NOT final;

-- Compute decimal Credits once from the observed token buckets and a pinned
-- per-million rate. The quoted prices already include any applicable multiplier.
CREATE VIEW measured_work AS
SELECT attempt_id, subject ->> 'kind' AS purpose, provider, model, final,
       receipt ->> 'outcome' AS outcome,
       (receipt ->> 'elapsed_ms')::numeric AS elapsed_ms,
       (receipt #>> '{tokens,input}')::numeric AS input_tokens,
       (receipt #>> '{tokens,cached_input}')::numeric AS cached_input_tokens,
       (receipt #>> '{tokens,output}')::numeric AS output_tokens,
       (receipt ->> 'charged_credits')::numeric AS charged_credits,
       (((receipt #>> '{tokens,input}')::numeric - (receipt #>> '{tokens,cached_input}')::numeric)
            * (receipt #>> '{rates,input}')::numeric
          + (receipt #>> '{tokens,cached_input}')::numeric * (receipt #>> '{rates,cached_input}')::numeric
          + (receipt #>> '{tokens,output}')::numeric * (receipt #>> '{rates,output}')::numeric)
          / 1000000::numeric AS estimate
FROM work_receipts;

CREATE TRIGGER notify_budget
AFTER INSERT ON review_budgets FOR EACH ROW EXECUTE FUNCTION notify_finding_change();
CREATE TRIGGER notify_usage
AFTER INSERT OR UPDATE ON work_receipts FOR EACH ROW EXECUTE FUNCTION notify_finding_change();

-- Workbench and cost reporting see exactly the same active review population.
-- Only the most recent attempt is actionable. Earlier gaps remain historical.
CREATE INDEX check_attempts_latest
    ON check_attempts (registration_id, created_at DESC, attempt_id DESC);
CREATE VIEW public_check_work AS
SELECT b.approval_id, b.revision, r.source_id, r.event_id, latest.attempt_id,
       latest.through, latest.created_at, latest.result IS NULL AS pending, latest.job_id
FROM check_registrations r JOIN check_bindings b USING (approval_id)
CROSS JOIN LATERAL (
    SELECT a.attempt_id, a.through, a.created_at, a.result, a.job_id
    FROM check_attempts a
    WHERE a.registration_id = r.registration_id
    ORDER BY a.created_at DESC, a.attempt_id DESC LIMIT 1
) latest
WHERE NOT b.private AND b.revoked_at IS NULL AND b.superseded_through IS NULL
  AND (latest.result IS NULL OR latest.result ->> 'outcome' = 'inconclusive');

CREATE TABLE codex_models (
    singleton boolean PRIMARY KEY CHECK (singleton),
    models jsonb NOT NULL
);
