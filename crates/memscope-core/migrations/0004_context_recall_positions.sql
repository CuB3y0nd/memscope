CREATE OR REPLACE VIEW verified_context_recalls AS
SELECT context.source_id,
       context.event_id AS context_event_id,
       context.run_id,
       context.position AS context_position,
       context.received_at,
       context.observation ->> 'session_id' AS session_id,
       recall.event_id AS retrieval_event_id,
       slot.position AS recall_position,
       recall.observation #> '{payload,hits}' AS recall_hits,
       version.version_id,
       recall.position AS retrieval_position
  FROM journal_events context
  JOIN journal_events recall
    ON recall.source_id = context.source_id
   AND recall.event_id = context.observation #>> '{payload,retrieval,event_id}'
   AND recall.observation #>> '{payload,kind}' = 'retrieval'
   AND recall.observation ->> 'session_id' = context.observation ->> 'session_id'
 CROSS JOIN LATERAL (
     SELECT (context.observation #>> '{payload,retrieval,position}')::int AS position
 ) slot
 CROSS JOIN LATERAL (
     SELECT (recall.observation #> '{payload,hits}') -> slot.position AS value
 ) hit
  LEFT JOIN memory_versions version
    ON version.source_id = context.source_id
   AND version.version_id = hit.value ->> 'mutation_event_id'
   AND version.native_id = hit.value ->> 'native_id'
   AND version.body = hit.value ->> 'text'
 WHERE context.observation #>> '{payload,kind}' = 'context_use'
   AND hit.value ->> 'native_id' = context.observation #>> '{payload,retrieval,native_id}'
   AND hit.value ->> 'text' = context.observation #>> '{payload,fragment}';
