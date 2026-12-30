WITH open_findings AS (
    SELECT f.revision,
        EXISTS (
            SELECT 1 FROM finding_use_signals signal
            JOIN current_reviewed_memory_writes review USING (finding_revision)
            JOIN reviewable_model_requests request ON request.position = signal.context_position
            WHERE signal.finding_revision = f.revision
        ) AS verified_use,
        ($1 AND target.target_id IS NOT NULL AND target.declined_at IS NULL
            AND approval.target_id IS NULL AND latest.report ? 'recovery'
            AND repair_candidate_current(latest.revision)) AS awaiting_approval,
        CASE WHEN latest.revision IS NOT NULL THEN jsonb_build_object(
            'outcome', latest.report ->> 'outcome', 'repair', lifecycle.state,
            'declined', $1 AND target.declined_at IS NOT NULL AND approval.target_id IS NULL
        ) || CASE WHEN latest.report #>> '{recovery,original_memory}' = latest.report #>> '{recovery,replacement_memory}'
             THEN '{"related_only":true}'::jsonb ELSE '{}'::jsonb END
        END AS comparison
    FROM public_finding_revisions f
    LEFT JOIN LATERAL (
        SELECT revision, report FROM finding_experiments e
        WHERE e.finding_revision = f.revision AND e.withdrawn_at IS NULL
        ORDER BY revision DESC LIMIT 1
    ) latest ON true
    LEFT JOIN repair_candidates candidate ON candidate.comparison_revision = latest.revision
    LEFT JOIN repair_targets target ON target.comparison_revision = candidate.comparison_revision
        AND target.native_scope = candidate.native_scope AND target.baseline_sha256 = candidate.baseline_sha256
    LEFT JOIN repair_approvals approval ON approval.comparison_revision = latest.revision
    CROSS JOIN LATERAL (SELECT repair_approval(latest.revision, f.current) ->> 'state' AS state) lifecycle
    WHERE f.current AND (
        lifecycle.state IS DISTINCT FROM 'verified'
        OR latest.report #>> '{recovery,original_memory}' = latest.report #>> '{recovery,replacement_memory}'
    )
), priority AS (
    SELECT * FROM open_findings
    ORDER BY awaiting_approval DESC, verified_use DESC, revision DESC LIMIT 5
)
SELECT (SELECT count(*)::text FROM open_findings) AS open_findings,
       (SELECT count(*)::text FROM open_findings WHERE verified_use) AS used_findings,
       (SELECT count(*)::text FROM open_findings WHERE awaiting_approval) AS awaiting_approval,
       EXISTS (SELECT 1 FROM journal_capture_gaps WHERE definite) AS capture_gaps_reported,
       COALESCE((SELECT jsonb_agg(to_jsonb(p) ORDER BY awaiting_approval DESC, verified_use DESC, revision DESC)
                 FROM priority p), '[]'::jsonb) AS priority
