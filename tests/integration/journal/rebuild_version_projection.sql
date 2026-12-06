INSERT INTO memory_versions (source_id, version_id, position, native_id, body)
SELECT source_id, event_id, position, observation #>> '{payload,native_id}',
       observation #>> '{payload,text}'
  FROM journal_events
 WHERE observation #>> '{payload,kind}' = 'mutation';
