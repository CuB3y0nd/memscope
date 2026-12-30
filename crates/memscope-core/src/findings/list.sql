WITH current_exceptions AS (
    SELECT f.revision, f.result
    FROM public_finding_revisions f WHERE f.current
    UNION ALL
    SELECT NULL, a.result
    FROM public_check_work w JOIN check_attempts a USING (attempt_id)
    WHERE NOT w.pending AND a.input_revision IS NOT DISTINCT FROM (
        SELECT max(i.revision)
        FROM check_inputs i
        WHERE i.approval_id = w.approval_id AND i.source_id = w.source_id AND i.event_id = w.event_id
    )
), ranked AS (
    SELECT revision, result, result ->> 'check_id' AS id,
        (result ->> 'checked_at')::timestamptz AS checked_at
    FROM current_exceptions
), selected AS (
    SELECT * FROM ranked
    WHERE $1::text IS NULL OR (checked_at, id) < (
        SELECT (a.result ->> 'checked_at')::timestamptz, a.attempt_id
        FROM check_attempts a
        JOIN check_registrations r USING (registration_id)
        JOIN check_bindings b USING (approval_id)
        WHERE a.attempt_id = $1 AND NOT b.private
            AND a.result ->> 'outcome' IN ('violated', 'inconclusive')
    )
    ORDER BY checked_at DESC, id DESC LIMIT $2
)
SELECT s.id, s.revision, s.result, NULLIF(left(CASE
    WHEN e.observation #>> '{payload,kind}' = 'mutation'
        THEN COALESCE(v.body, e.observation #>> '{payload,text}')
    WHEN e.observation #>> '{payload,kind}' = 'retrieval' THEN e.observation #>> '{payload,query}'
    WHEN e.observation #>> '{payload,kind}' = 'task_result'
        AND jsonb_typeof(e.observation #> '{payload,output}') = 'string'
        THEN e.observation #>> '{payload,output}'
END, 180), '') AS preview
FROM selected s
LEFT JOIN journal_events e ON s.revision IS NULL
    AND e.source_id = s.result #>> '{subject,source_id}'
    AND e.event_id = s.result #>> '{subject,event_id}'
    AND e.position <= (s.result ->> 'through')::bigint
LEFT JOIN memory_version_content v ON v.source_id = e.source_id AND v.position = e.position
    AND v.version_id = e.observed_version_id
ORDER BY s.checked_at DESC, s.id DESC
