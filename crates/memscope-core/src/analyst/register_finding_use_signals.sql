INSERT INTO finding_use_signals (finding_revision, context_position, retrieval_position, memory_index, recall_slot)
SELECT DISTINCT ON (review.finding_revision)
    review.finding_revision, link.context_position, link.retrieval_position, link.memory_index,
    link.recall_position AS recall_slot
FROM verified_context_recalls link
JOIN journal_events context ON context.position = link.context_position
JOIN journal_sources execution ON execution.source_id = context.source_id
    AND execution.complete_context_mapping
JOIN memory_version_content version ON version.source_id = link.retrieval_source_id
    AND version.version_id = link.version_id
JOIN current_reviewed_memory_writes review ON review.source_id = version.source_id
    AND review.version_id = version.version_id
CROSS JOIN LATERAL (
    SELECT CASE context.observation #>> '{payload,request,status}'
        WHEN 'available' THEN context.observation #>> '{payload,request,text}'
        WHEN 'not_captured' THEN (
            SELECT CASE WHEN position(decode('00', 'hex') IN assembled.bytes) = 0
                  THEN convert_from(assembled.bytes, 'UTF8') END
            FROM (
                SELECT string_agg(chunk.bytes, ''::bytea ORDER BY chunk.chunk_index) AS bytes
                FROM content_refs owner
                JOIN content_objects input USING (content_id)
                JOIN content_chunks chunk USING (content_id)
                WHERE owner.source_id = context.source_id AND owner.event_id = context.event_id
                    AND owner.field = 'model_request' AND input.verified AND input.source_complete
                    AND input.byte_length <= 262144
            ) assembled
        )
    END AS body
) request
CROSS JOIN LATERAL (
    SELECT CASE WHEN pg_input_is_valid(request.body, 'jsonb')
                THEN request.body::jsonb -> 'messages' END AS messages
) submitted
WHERE link.context_position = ANY($1)
  AND ($2::bigint IS NULL OR link.retrieval_position = $2)
  AND ($3::bigint IS NULL OR review.finding_revision = $3)
  AND link.retrieval_position <= $4 AND version.position <= $4
  AND NOT EXISTS (SELECT 1 FROM finding_use_signals existing WHERE existing.finding_revision = review.finding_revision)
  AND context.observation #>> '{payload,mapping_coverage}' = 'complete'
  AND jsonb_array_length(context.observation #> '{payload,memories}' -> link.memory_index::int
      -> 'sources') = 1
  AND context.observation #> '{payload,memories}' -> link.memory_index::int
      #>> '{injected,status}' = 'available'
  AND context.observation #> '{payload,memories}' -> link.memory_index::int
      #>> '{injected,text}' = version.body
  AND (
      SELECT count(*) FROM jsonb_array_elements(context.observation #> '{payload,memories}') fragment
      WHERE fragment #>> '{injected,text}' = version.body
  ) = 1
  AND (
      SELECT sum((length(message ->> 'content') - length(replace(message ->> 'content', version.body, '')))
                 / NULLIF(length(version.body), 0))
      FROM jsonb_array_elements(
          CASE WHEN jsonb_typeof(submitted.messages) = 'array' THEN submitted.messages ELSE '[]'::jsonb END
      ) message
      WHERE jsonb_typeof(message -> 'content') = 'string'
  ) = 1
ORDER BY review.finding_revision, GREATEST(link.context_position, link.retrieval_position), link.context_position,
         link.memory_index, recall_slot
ON CONFLICT (finding_revision) DO NOTHING;
