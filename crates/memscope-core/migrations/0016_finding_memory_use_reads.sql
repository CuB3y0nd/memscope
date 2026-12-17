-- Both admission and readback require the current approved revision and
-- retained inputs of the review. Keep the original check cut separate.
CREATE VIEW current_reviewed_memory_writes AS
SELECT f.revision AS finding_revision, version.source_id, version.version_id, checked.through
FROM public_finding_revisions f
JOIN finding_revisions review ON review.revision = f.revision
JOIN check_attempts checked ON checked.attempt_id = review.check_id
JOIN check_registrations r ON r.registration_id = f.finding_id
JOIN rule_bindings b ON b.rule_id = r.rule_id AND b.registered_check = 'source_fidelity'
JOIN memory_write_extractions provenance ON provenance.source_id = r.source_id
    AND provenance.write_event_id = r.event_id
JOIN memory_version_content version ON version.source_id = provenance.source_id
    AND version.position = provenance.write_position AND version.version_id = provenance.version_id
JOIN journal_events extract ON extract.position = provenance.extraction_position
LEFT JOIN content_refs owner ON owner.source_id = extract.source_id
    AND owner.event_id = extract.event_id AND owner.field = 'model_request'
LEFT JOIN content_objects request ON request.content_id = owner.content_id
WHERE f.current AND version.body IS NOT NULL
  AND provenance.extraction_position <= checked.through AND version.position <= checked.through
  AND (
      (
          extract.observation #>> '{payload,inputs,request,status}' = 'available'
          AND extract.observation #>> '{payload,inputs,request,text}' IS NOT NULL
      ) OR (
          extract.observation #>> '{payload,inputs,request,status}' = 'not_captured'
          AND request.verified AND request.source_complete AND request.byte_length <= 262144
      )
  );

-- Wake the Workbench after asynchronous admission, independently of capture.
CREATE TRIGGER notify_finding_memory_use
AFTER INSERT OR DELETE ON finding_use_signals FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();
