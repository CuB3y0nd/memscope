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

-- Retain a scoped, sanitized result in the Finding's own Journal. Never
-- resolve an isolated arm's evidence under this Journal's read authority.
CREATE TABLE finding_experiments (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    experiment_id uuid NOT NULL UNIQUE,
    finding_revision bigint NOT NULL REFERENCES finding_revisions (revision) ON DELETE CASCADE,
    report jsonb NOT NULL,
    approved_by text NOT NULL,
    withdrawn_at timestamptz
);
CREATE INDEX finding_experiments_by_finding
    ON finding_experiments (finding_revision, revision DESC) WHERE withdrawn_at IS NULL;

CREATE TRIGGER notify_finding_experiment
AFTER INSERT OR UPDATE OR DELETE ON finding_experiments FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();

-- Keep application prerequisites with the exact publication that proved them.
CREATE TABLE repair_candidates (
    comparison_revision bigint PRIMARY KEY REFERENCES finding_experiments (revision) ON DELETE CASCADE,
    baseline_sha256 text NOT NULL,
    comparison_sha256 text NOT NULL,
    native_scope text NOT NULL,
    replacements jsonb NOT NULL CHECK (
        jsonb_typeof(replacements) = 'array' AND jsonb_array_length(replacements) BETWEEN 1 AND 4
    ),
    related_findings jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (
        jsonb_typeof(related_findings) = 'array' AND jsonb_array_length(related_findings) <= 4
    ),
    image_sha256 text NOT NULL,
    recheck_contract jsonb NOT NULL
);

-- A local owner identifies a dedicated, stopped instance restored from a
-- qualified baseline. Registration is immutable and does not dispatch work.
CREATE TABLE repair_targets (
    target_id uuid PRIMARY KEY,
    comparison_revision bigint NOT NULL UNIQUE REFERENCES repair_candidates ON DELETE CASCADE,
    declined_at timestamptz,
    label text NOT NULL,
    baseline_sha256 text NOT NULL,
    native_scope text NOT NULL,
    staged boolean NOT NULL CHECK (staged),
    registered_by text NOT NULL DEFAULT current_user
);

CREATE TRIGGER notify_repair_target
AFTER INSERT OR UPDATE ON repair_targets FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();

CREATE TABLE repair_approvals (
    comparison_revision bigint PRIMARY KEY REFERENCES repair_candidates (comparison_revision) ON DELETE CASCADE,
    target_id uuid NOT NULL REFERENCES repair_targets,
    expires_at_seconds bigint NOT NULL,
    approved_by text NOT NULL DEFAULT current_user
);

CREATE TRIGGER notify_repair_approval
AFTER INSERT OR DELETE ON repair_approvals FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();

-- The unique target and approval make dispatch single-use even under concurrent
-- executors. An absent receipt never restores permission to write.
CREATE TABLE repair_applications (
    application_id uuid PRIMARY KEY,
    comparison_revision bigint NOT NULL UNIQUE REFERENCES repair_approvals,
    target_id uuid NOT NULL UNIQUE REFERENCES repair_targets,
    issued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    issued_to text NOT NULL DEFAULT current_user,
    promotion_authorized_at timestamptz,
    receipt jsonb,
    target_journal uuid NOT NULL UNIQUE,
    reservation jsonb,
    recheck_interrupted boolean NOT NULL DEFAULT false,
    verification jsonb,
    result jsonb,
    CHECK (receipt ->> 'commit' IS DISTINCT FROM 'committed' OR promotion_authorized_at IS NOT NULL),
    CHECK (reservation IS NULL OR receipt ->> 'commit' IS NOT DISTINCT FROM 'committed'),
    CHECK (NOT recheck_interrupted OR receipt ->> 'commit' IS NOT DISTINCT FROM 'committed'),
    CHECK ((verification IS NULL) = (result IS NULL)),
    CHECK (verification IS NULL OR reservation IS NOT NULL)
);

CREATE TRIGGER notify_repair_application
AFTER INSERT OR UPDATE ON repair_applications FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();

-- The authority for an additional write can be withdrawn independently of
-- the Finding that opened the investigation.
CREATE FUNCTION repair_candidate_current(comparison bigint)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1
        FROM repair_candidates c
        WHERE c.comparison_revision = comparison
          AND NOT EXISTS (
              SELECT 1
              FROM jsonb_to_recordset(c.related_findings) AS related(id text, revision text)
              WHERE NOT EXISTS (
                  SELECT 1 FROM public_finding_revisions f
                  WHERE f.finding_id = related.id AND f.revision::text = related.revision AND f.current
              )
          )
    )
$$;

-- Project the same bounded status after a local approval and on Workbench reads.
CREATE FUNCTION repair_approval(comparison bigint, current_finding boolean)
RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'target_label', t.label,
        'expires_at', a.expires_at_seconds::text,
        'state', CASE
          WHEN app.result IS NOT NULL THEN
            CASE WHEN app.result @> '{"state":"satisfied","behavior":"satisfied","regression":"satisfied","capture_complete":true}' THEN 'verified'
                 ELSE 'failed' END
          WHEN app.recheck_interrupted THEN 'recheck_unavailable'
          WHEN app.reservation IS NOT NULL THEN 'rechecking'
          WHEN app.receipt IS NOT NULL THEN app.receipt ->> 'commit'
          WHEN app.application_id IS NOT NULL THEN 'applying'
          WHEN NOT current_finding OR NOT repair_candidate_current(comparison) THEN 'stale'
          WHEN a.expires_at_seconds <= extract(epoch FROM statement_timestamp()) THEN 'expired'
          ELSE 'approved'
        END,
        'recheck', app.result
    )
    FROM repair_approvals a JOIN repair_targets t USING (target_id)
    LEFT JOIN repair_applications app ON app.comparison_revision = a.comparison_revision
    WHERE a.comparison_revision = comparison
$$;
