WITH changes AS MATERIALIZED (
    SELECT event_position, finding_revision
    FROM finding_use_changes WHERE id = ANY($1)
), candidates AS (
    SELECT link.*, NULL::bigint AS finding_revision
    FROM changes c JOIN verified_context_recalls link ON link.context_position = c.event_position
    UNION ALL
    SELECT link.*, NULL::bigint AS finding_revision
    FROM changes c JOIN verified_context_recalls link ON link.retrieval_position = c.event_position
    UNION ALL
    SELECT link.*, f.revision AS finding_revision
    FROM changes c
    JOIN finding_revisions f ON f.revision = c.finding_revision
    JOIN check_registrations r ON r.registration_id = f.finding_id
    JOIN journal_events write ON write.source_id = r.source_id AND write.event_id = r.event_id
    JOIN verified_context_recalls link ON link.retrieval_source_id = write.source_id
        AND link.recall_hits @> jsonb_build_array(jsonb_build_object('mutation_event_id', write.event_id))
        AND link.version_id = write.observed_version_id
)
INSERT INTO finding_use_signals (finding_revision, context_position, recall_position, memory_index, recall_slot)
SELECT DISTINCT ON (f.revision)
    f.revision, c.context_position, c.retrieval_position, c.memory_index, c.recall_position
FROM candidates c
JOIN memory_version_content version ON version.source_id = c.retrieval_source_id
    AND version.version_id = c.version_id
JOIN journal_events write ON write.source_id = version.source_id AND write.position = version.position
JOIN check_registrations r ON r.source_id = write.source_id AND r.event_id = write.event_id
JOIN rule_bindings b ON b.rule_id = r.rule_id AND b.registered_check = 'source_fidelity'
JOIN public_finding_revisions f ON f.finding_id = r.registration_id AND f.current
JOIN journal_events context ON context.position = c.context_position
WHERE (c.finding_revision IS NULL OR c.finding_revision = f.revision)
  AND context.observation #>> '{payload,mapping_coverage}' IN ('complete', 'partial')
  AND jsonb_array_length(context.observation #> '{payload,memories}' -> c.memory_index::int
      -> 'sources') = 1
  AND context.observation #> '{payload,memories}' -> c.memory_index::int
      #>> '{injected,status}' = 'available'
  AND context.observation #> '{payload,memories}' -> c.memory_index::int
      #>> '{injected,text}' = version.body
ORDER BY f.revision, GREATEST(c.context_position, c.retrieval_position), c.context_position,
         c.memory_index, c.recall_position
ON CONFLICT (finding_revision) DO NOTHING;
