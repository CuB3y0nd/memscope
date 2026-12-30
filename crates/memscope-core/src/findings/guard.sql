-- Bind the read-only publisher to the exact deployment and native lifecycle.
WITH scope AS MATERIALIZED (
    SELECT b.source_id, b.native_write_scope, b.native_write_lifecycle
    FROM journal_sources b
    JOIN journal_sources e ON e.source_id = $2 AND e.kind = 'execution'
    WHERE b.source_id = $1 AND b.kind = 'backend'
      AND b.backend_profile -> 'observations' ? 'recall_revision'
      AND b.native_write_scope IS NOT NULL AND b.native_write_lifecycle IS NOT NULL
), active AS MATERIALIZED (
    SELECT approval_id, approved_through, registered_check
    FROM check_bindings JOIN scope USING (source_id)
    WHERE registered_check IN ('source_fidelity', 'state_transition')
      AND NOT private AND continuous_through IS NOT NULL
      AND revoked_at IS NULL AND superseded_through IS NULL
), decisions AS MATERIALIZED (
    SELECT r.event_id, c.approval_id, latest.through, c.registered_check, r.basis_position, NULL::jsonb AS finding
    FROM scope s
    JOIN check_registrations r ON r.source_id = s.source_id
    JOIN active c ON c.approval_id = r.approval_id
    CROSS JOIN LATERAL (
        SELECT a.result, a.through FROM check_attempts a
        WHERE a.registration_id = r.registration_id
        ORDER BY a.created_at DESC, a.attempt_id DESC LIMIT 1
    ) latest
    WHERE latest.result ->> 'outcome' = 'satisfied' AND latest.result -> 'gaps' = '[]'::jsonb
      AND r.basis_position IS NULL
    UNION ALL
    SELECT r.event_id, r.approval_id, a.through, b.registered_check, r.basis_position,
           jsonb_build_object('id', f.finding_id, 'revision', f.revision::text)
    FROM scope s
    JOIN check_registrations r ON r.source_id = s.source_id
    JOIN check_bindings b ON b.approval_id = r.approval_id
        AND b.registered_check IN ('source_fidelity', 'state_transition')
    JOIN public_finding_revisions visible ON visible.finding_id = r.registration_id AND visible.current
    JOIN finding_revisions f ON f.revision = visible.revision
    JOIN check_attempts a ON a.attempt_id = f.check_id
), qualified AS MATERIALIZED (
    -- Anchor every evidence lookup to one recorded decision and its original cut.
    SELECT event.event_id, event.position AS write_position, event.run_id, event.session_id,
           event.observation #>> '{payload,extraction_event_id}' AS extraction,
           version.native_id, event.observation #>> '{payload,native_write,position}' AS position,
           version.body, decision.approval_id, decision.finding
    FROM scope s
    JOIN decisions decision ON true
    CROSS JOIN LATERAL (
        SELECT event.*
        FROM journal_events event
        WHERE event.source_id = s.source_id AND event.event_id = decision.event_id
          AND event.position <= decision.through
          AND event.observation #>> '{payload,native_write,native_scope}' = s.native_write_scope
          AND event.observation #>> '{payload,native_write,scope_lifecycle}' = s.native_write_lifecycle
          AND event.observation #>> '{payload,native_write,position}' IS NOT NULL
          AND CASE decision.registered_check
              WHEN 'source_fidelity' THEN EXISTS (
                  SELECT FROM reviewable_write_sources evidence
                  WHERE evidence.source_id = s.source_id AND evidence.write_event_id = event.event_id
                    AND evidence.write_position <= decision.through
                    AND evidence.extraction_position <= decision.through
              )
              WHEN 'state_transition' THEN EXISTS (
                  SELECT FROM reviewable_state_change_at(s.source_id, event.event_id, decision.through, decision.basis_position)
              )
              ELSE false
          END
        OFFSET 0
    ) event
    JOIN memory_version_content version ON version.source_id = event.source_id
        AND version.position = event.position AND version.body IS NOT NULL
), satisfied AS MATERIALIZED (
    SELECT q.* FROM qualified q JOIN active a USING (approval_id)
    WHERE q.finding IS NULL AND q.write_position > a.approved_through
), entries AS (
    SELECT native_id, position, body, finding FROM qualified WHERE finding IS NOT NULL
    UNION ALL
    SELECT DISTINCT q.native_id, q.position, q.body, NULL::jsonb
    FROM satisfied q CROSS JOIN scope s
    LEFT JOIN journal_events start ON start.source_id = $2
        AND start.run_id = q.run_id AND start.session_id = q.session_id
        AND start.observation #>> '{payload,kind}' = 'task_started'
    WHERE NOT EXISTS (
        SELECT FROM qualified flagged
        WHERE flagged.event_id = q.event_id AND flagged.finding IS NOT NULL
    ) AND NOT EXISTS (
        -- An earlier pass cannot clear the same version while a later,
        -- authorized withdrawal is awaiting its independent decision.
        SELECT FROM check_registrations recheck
        JOIN active a ON a.approval_id = recheck.approval_id
        CROSS JOIN LATERAL (
            SELECT result, through FROM check_attempts attempt
            WHERE attempt.registration_id = recheck.registration_id
            ORDER BY created_at DESC, attempt_id DESC LIMIT 1
        ) latest
        WHERE recheck.source_id = s.source_id AND recheck.event_id = q.event_id
          AND recheck.basis_position IS NOT NULL
          AND (latest.result->>'outcome' IS DISTINCT FROM 'satisfied'
              OR latest.result->'gaps' IS DISTINCT FROM '[]'::jsonb)
          AND EXISTS (
              SELECT FROM reviewable_state_change_at(
                  s.source_id, q.event_id, latest.through, recheck.basis_position
              )
          )
    ) AND NOT EXISTS (
        SELECT FROM active a
        WHERE q.write_position > a.approved_through
          AND CASE a.registered_check
              WHEN 'source_fidelity' THEN q.extraction IS NOT NULL
              -- An unobserved task entry cannot certify that a write was ordinary.
              WHEN 'state_transition' THEN q.run_id IS NOT NULL
                  AND (start.position IS NULL OR EXISTS (
                      SELECT FROM trusted_change_notices notice
                      WHERE notice.run_id = q.run_id AND notice.session_id = q.session_id
                  ))
              ELSE false
          END
          AND NOT EXISTS (
              SELECT FROM satisfied other
              WHERE other.event_id = q.event_id AND other.approval_id = a.approval_id
          )
    )
)
SELECT s.native_write_scope, s.native_write_lifecycle,
       COALESCE((SELECT jsonb_agg(to_jsonb(entry))
                 FROM (SELECT * FROM entries LIMIT $3) entry), '[]') AS entries
FROM scope s WHERE EXISTS (SELECT FROM active)
