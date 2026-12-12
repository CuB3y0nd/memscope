CREATE INDEX journal_recalled_versions
    ON journal_events USING gin ((observation #> '{payload,hits}') jsonb_path_ops)
    WHERE observation #>> '{payload,kind}' = 'retrieval';

CREATE VIEW verified_context_recalls AS
SELECT context.source_id,
       context.event_id AS context_event_id,
       context.run_id,
       context.position AS context_position,
       context.received_at,
       context.observation ->> 'session_id' AS session_id,
       memory.ordinality - 1 AS memory_index,
       origin.ordinality - 1 AS source_index,
       recall.source_id AS retrieval_source_id,
       recall.event_id AS retrieval_event_id,
       slot.position AS recall_position,
       recall.observation #> '{payload,hits}' AS recall_hits,
       resolved.version_id,
       recall.position AS retrieval_position
  FROM journal_events context
  JOIN journal_sources execution
    ON execution.source_id = context.source_id AND execution.kind = 'execution'
 CROSS JOIN LATERAL jsonb_array_elements(
     context.observation #> '{payload,memories}'
 ) WITH ORDINALITY memory(value, ordinality)
 CROSS JOIN LATERAL jsonb_array_elements(
     memory.value -> 'sources'
 ) WITH ORDINALITY origin(value, ordinality)
  JOIN journal_events recall
    ON recall.source_id = origin.value ->> 'source_id'
   AND recall.event_id = origin.value ->> 'event_id'
   AND recall.observation #>> '{payload,kind}' = 'retrieval'
   AND recall.run_id = context.run_id
   AND recall.session_id IS NOT DISTINCT FROM context.session_id
  JOIN journal_sources backend
    ON backend.source_id = recall.source_id AND backend.kind = 'backend'
 CROSS JOIN LATERAL (
     SELECT (origin.value ->> 'position')::int AS position
 ) slot
 CROSS JOIN LATERAL (
     SELECT (recall.observation #> '{payload,hits}') -> slot.position AS value
 ) hit
 CROSS JOIN LATERAL resolve_recall_slots(recall.source_id, recall.position, jsonb_build_array(hit.value), slot.position, NULL)
     resolved
 WHERE context.observation #>> '{payload,kind}' = 'context_use'
   AND hit.value ->> 'native_id' = origin.value ->> 'native_id';
