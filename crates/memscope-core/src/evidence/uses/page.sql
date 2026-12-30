-- Bind to an authenticated version and an inclusive knowledge cut. The
-- last row is a lookahead for the next cursor. Parameters in order are
-- the source, version, optional cut, exclusive upper bound, fetch count and
-- optional native identity required by a typed MemoryRef.
SELECT usage.source_id, usage.run_id, usage.session_id, usage.context_event_id,
       usage.context_position AS position,
       COALESCE($3::bigint, watermark.position) AS through,
       to_char(usage.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at
FROM memory_versions version
JOIN journal_events capture ON capture.position = version.position
CROSS JOIN journal_cursor watermark
LEFT JOIN LATERAL (
    SELECT submission.*
    FROM (
        -- Merge two ordered index scans, one for known revisions and one for
        -- contexts delivered ahead of their recalls. A request can be in both.
        SELECT DISTINCT ON (context_position) context_position
        FROM (
            (SELECT context_position FROM context_memory_keys
             WHERE source_id = version.source_id AND native_id = version.native_id
               AND native_position = (capture.observation #>> '{payload,native_write,position}')::numeric
             ORDER BY context_position DESC)
            UNION ALL
            (SELECT context_position FROM context_memory_keys
             WHERE source_id = version.source_id AND native_id = version.native_id
               AND native_position IS NULL
             ORDER BY context_position DESC)
        ) possible
        WHERE context_position <= LEAST(COALESCE($3, watermark.position), $4::bigint - 1)
        ORDER BY context_position DESC
    ) candidate
    -- Recheck original slots, registration, the commit and the read cut.
    CROSS JOIN LATERAL (
        SELECT source_id, run_id, session_id, context_event_id, context_position, received_at
        FROM verified_context_recalls
        WHERE context_position = candidate.context_position
          AND retrieval_source_id = version.source_id
          AND version_id = version.version_id
          AND retrieval_position <= COALESCE($3, watermark.position)
        LIMIT 1
    ) submission
    WHERE EXISTS (
        SELECT 1 FROM recall_revisions
        WHERE source_id = version.source_id AND native_id = version.native_id
          AND native_position = (capture.observation #>> '{payload,native_write,position}')::numeric
          AND retrieval_position <= COALESCE($3, watermark.position)
    )
    ORDER BY candidate.context_position DESC
    LIMIT $5
) usage ON true
WHERE version.source_id = $1 AND version.version_id = $2
  AND ($6::text IS NULL OR version.native_id = $6)
  AND version.position <= COALESCE($3, watermark.position)
ORDER BY usage.context_position DESC
