, selected AS (
    SELECT * FROM public_results
    WHERE $4::text IS NULL OR
        (checked_at::timestamptz, id) <
        (SELECT checked_at::timestamptz, id FROM public_results WHERE id = $4)
    ORDER BY checked_at::timestamptz DESC, id DESC LIMIT $5
)
SELECT jsonb_build_object('id', r.id, 'name', r.name, 'subject_kind', r.subject_kind,
    'checked_at', r.checked_at, 'outcome', r.outcome,
    'preview', NULLIF(left(CASE r.subject_kind
        WHEN 'mutation' THEN COALESCE(v.body, e.observation #>> '{payload,text}')
        WHEN 'retrieval' THEN e.observation #>> '{payload,query}'
        WHEN 'task_result' THEN CASE WHEN jsonb_typeof(e.observation #> '{payload,output}') = 'string'
            THEN e.observation #>> '{payload,output}' END
    END, 180), ''))
FROM selected r JOIN journal_events e USING (source_id, event_id)
LEFT JOIN memory_version_content v ON v.source_id = e.source_id AND v.version_id = e.observed_version_id
ORDER BY r.checked_at::timestamptz DESC, r.id DESC
