-- Keep application prerequisites with the exact publication that proved them.
CREATE TABLE repair_candidates (
    comparison_revision bigint PRIMARY KEY REFERENCES finding_experiments (revision) ON DELETE CASCADE,
    baseline_sha256 text NOT NULL,
    comparison_sha256 text NOT NULL,
    native_scope text NOT NULL,
    native_id text NOT NULL
);

-- A local owner identifies a dedicated, stopped instance restored from a
-- qualified baseline. Registration is immutable and does not dispatch work.
CREATE TABLE demo_repair_targets (
    target_id uuid PRIMARY KEY,
    label text NOT NULL,
    baseline_sha256 text NOT NULL,
    native_scope text NOT NULL,
    registered_by text NOT NULL DEFAULT current_user
);

CREATE TABLE demo_repair_approvals (
    comparison_revision bigint PRIMARY KEY REFERENCES repair_candidates (comparison_revision) ON DELETE CASCADE,
    target_id uuid NOT NULL REFERENCES demo_repair_targets,
    expires_at_seconds bigint NOT NULL,
    approved_by text NOT NULL DEFAULT current_user
);

CREATE TRIGGER notify_demo_repair_approval
AFTER INSERT OR DELETE ON demo_repair_approvals FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();

-- Project the same bounded status after a local approval and on Workbench reads.
CREATE FUNCTION demo_repair_approval(comparison bigint, current_finding boolean)
RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'demo', t.label,
        'expires_at', a.expires_at_seconds::text,
        'state', CASE
          WHEN NOT current_finding THEN 'stale'
          WHEN a.expires_at_seconds <= extract(epoch FROM statement_timestamp()) THEN 'expired'
          ELSE 'approved'
        END
    )
    FROM demo_repair_approvals a JOIN demo_repair_targets t USING (target_id)
    WHERE a.comparison_revision = comparison
$$;
