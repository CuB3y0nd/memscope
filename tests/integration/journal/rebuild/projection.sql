INSERT INTO memory_versions (source_id, version_id, position, native_id)
SELECT source_id, observed_version_id, position, observation #>> '{payload,native_id}'
  FROM journal_events
 WHERE observed_version_id IS NOT NULL;
