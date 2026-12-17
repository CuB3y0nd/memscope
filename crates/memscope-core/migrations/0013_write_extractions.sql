-- Match the explicit native write reference in its captured producer scope.
-- The read boundary is supplied by each caller for both observations.
CREATE VIEW memory_write_extractions AS
SELECT write.source_id,
       write.operation_id,
       write.event_id AS write_event_id,
       write.position AS write_position,
       write.observed_version_id AS version_id,
       extraction.event_id AS extraction_event_id,
       extraction.position AS extraction_position
FROM journal_events write
JOIN journal_events extraction
  ON extraction.source_id = write.source_id
 AND extraction.event_id = write.observation #>> '{payload,extraction_event_id}'
 AND extraction.operation_id = write.operation_id
 AND extraction.session_id = write.session_id
 AND extraction.run_id IS NOT DISTINCT FROM write.run_id
 AND extraction.producer_id = write.producer_id
 AND extraction.producer_epoch = write.producer_epoch
 AND extraction.producer_sequence < write.producer_sequence
WHERE write.observed_version_id IS NOT NULL
  AND write.observation #>> '{payload,kind}' = 'mutation'
  AND write.observation #>> '{payload,change}' = 'write'
  AND extraction.observation #>> '{payload,kind}' = 'operation'
  AND extraction.observation #>> '{payload,name}' = 'extract'
  AND extraction.observation #>> '{payload,status}' = 'returned';
