-- Join directly to the named recall slot. Origins never require expanding
-- every hit or every other recall in the same Journal.
CREATE VIEW verified_context_origins AS
SELECT context.source_id, context.event_id AS context_event_id, context.run_id,
       context.position AS context_position, context.received_at, context.session_id,
       memory.ordinality - 1 AS memory_index, origin.ordinality - 1 AS source_index,
       recall.source_id AS retrieval_source_id, recall.event_id AS retrieval_event_id,
       slot.index AS recall_position, slot.hit ->> 'native_id' AS native_id,
       slot.hit ->> 'text' AS recalled_text,
       recall.position AS retrieval_position
FROM journal_events context
JOIN journal_sources execution ON execution.source_id = context.source_id AND execution.kind = 'execution'
CROSS JOIN LATERAL jsonb_array_elements(context.observation #> '{payload,memories}')
    WITH ORDINALITY memory(value, ordinality)
CROSS JOIN LATERAL jsonb_array_elements(memory.value -> 'sources')
    WITH ORDINALITY origin(value, ordinality)
JOIN journal_events recall ON recall.source_id = origin.value ->> 'source_id'
    AND recall.event_id = origin.value ->> 'event_id'
    AND recall.run_id = context.run_id AND recall.session_id IS NOT DISTINCT FROM context.session_id
    AND recall.observation #>> '{payload,kind}' = 'retrieval'
JOIN journal_sources backend ON backend.source_id = recall.source_id AND backend.kind = 'backend'
CROSS JOIN LATERAL (
    SELECT (origin.value ->> 'position')::integer AS index,
           recall.observation #> '{payload,hits}' -> (origin.value ->> 'position')::integer AS hit
) slot
WHERE context.observation #>> '{payload,kind}' = 'context_use'
    AND slot.hit ->> 'native_id' = origin.value ->> 'native_id';

-- Only a caller asking for a particular version pays for revision resolution.
-- Non-versioned uses (for example a mapping coverage check) read origins alone.
CREATE VIEW verified_context_recalls AS
SELECT origin.*, resolved.version_id, resolved.write_position
FROM verified_context_origins origin
LEFT JOIN verified_recall_versions resolved ON resolved.retrieval_position = origin.retrieval_position
    AND resolved.slot = origin.recall_position;
