INSERT INTO memory_versions (source_id, version_id, position, native_id)
SELECT source_id, observed_version_id, position, observation #>> '{payload,native_id}'
  FROM journal_events
 WHERE observed_version_id IS NOT NULL;

INSERT INTO recall_revisions
SELECT event.position, hit.slot, event.source_id, hit.native_id, hit.native_position
  FROM journal_events event
 CROSS JOIN LATERAL reported_recall_revisions(event.observation) hit
 WHERE event.observation #>> '{payload,kind}' = 'retrieval';

INSERT INTO context_memory_keys
SELECT keys.source_id, keys.native_id, keys.native_position, event.position
  FROM journal_events event
 CROSS JOIN LATERAL reported_context_keys(event.observation) keys
 WHERE event.observation #>> '{payload,kind}' = 'context_use';
