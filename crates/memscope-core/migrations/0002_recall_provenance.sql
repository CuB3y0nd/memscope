CREATE INDEX journal_recalled_versions
    ON journal_events USING gin ((observation #> '{payload,hits}') jsonb_path_ops)
    WHERE observation #>> '{payload,kind}' = 'retrieval';

CREATE INDEX journal_context_retrieval
    ON journal_events ((observation #>> '{payload,retrieval,source_id}'),
                       (observation #>> '{payload,retrieval,event_id}'))
    WHERE observation #>> '{payload,kind}' = 'context_use';

CREATE VIEW verified_context_recalls AS
SELECT context.source_id,
       context.event_id AS context_event_id,
       context.run_id,
       context.position AS context_position,
       context.received_at,
       context.observation ->> 'session_id' AS session_id,
       recall.source_id AS retrieval_source_id,
       recall.event_id AS retrieval_event_id,
       slot.position AS recall_position,
       recall.observation #> '{payload,hits}' AS recall_hits,
       version.version_id,
       recall.position AS retrieval_position
  FROM journal_events context
  JOIN journal_sources execution
    ON execution.source_id = context.source_id AND execution.kind = 'execution'
  JOIN journal_events recall
    ON recall.source_id = context.observation #>> '{payload,retrieval,source_id}'
   AND recall.event_id = context.observation #>> '{payload,retrieval,event_id}'
   AND recall.observation #>> '{payload,kind}' = 'retrieval'
   AND recall.run_id = context.run_id
   AND recall.observation ->> 'session_id' = context.observation ->> 'session_id'
  JOIN journal_sources backend
    ON backend.source_id = recall.source_id AND backend.kind = 'backend'
 CROSS JOIN LATERAL (
     SELECT (context.observation #>> '{payload,retrieval,position}')::int AS position
 ) slot
 CROSS JOIN LATERAL (
     SELECT (recall.observation #> '{payload,hits}') -> slot.position AS value
 ) hit
  LEFT JOIN journal_events capture
    ON capture.source_id = recall.source_id
   AND capture.event_id = hit.value ->> 'mutation_event_id'
   AND capture.observation #>> '{payload,kind}' = 'mutation'
  LEFT JOIN memory_versions version
    ON version.source_id = capture.source_id
   AND version.position = capture.position
   AND version.native_id = hit.value ->> 'native_id'
   AND version.body = hit.value ->> 'text'
 WHERE context.observation #>> '{payload,kind}' = 'context_use'
   AND hit.value ->> 'native_id' = context.observation #>> '{payload,retrieval,native_id}'
   AND hit.value ->> 'text' = context.observation #>> '{payload,fragment}';
