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

-- The owner of a model request is the exact submission or extraction event.
-- Merely checking a submission's coverage must not assemble the attachment.
CREATE VIEW verified_model_requests AS
SELECT event.position, capture.field ->> 'text' AS inline_body,
       attachment.content_id AS attachment_id, attachment.byte_length
FROM journal_events event
CROSS JOIN LATERAL (
    SELECT CASE event.observation #>> '{payload,kind}'
        WHEN 'context_use' THEN event.observation #> '{payload,request}'
        WHEN 'operation' THEN CASE WHEN event.observation #>> '{payload,name}' = 'extract'
            THEN event.observation #> '{payload,inputs,request}' END
    END AS field
) capture
LEFT JOIN content_refs owner ON owner.source_id = event.source_id AND owner.event_id = event.event_id
    AND owner.field = 'model_request' AND capture.field ->> 'status' = 'not_captured'
LEFT JOIN content_objects attachment ON attachment.content_id = owner.content_id
    AND attachment.source_complete AND attachment.verified
WHERE (capture.field ->> 'status' = 'available' AND NULLIF(capture.field ->> 'text', '') IS NOT NULL)
   OR attachment.content_id IS NOT NULL;

-- Bound a review read, never the retained evidence. Consumers that need only
-- availability project position alone. The byte join is evaluated on demand.
-- A NUL is valid captured UTF-8 but cannot be represented as PostgreSQL text.
CREATE VIEW reviewable_model_requests AS
SELECT request.position, COALESCE(request.inline_body, (
    SELECT CASE WHEN position(decode('00', 'hex') IN assembled.bytes) = 0
                THEN convert_from(assembled.bytes, 'UTF8') END
    FROM (
        SELECT string_agg(chunk.bytes, ''::bytea ORDER BY chunk.chunk_index) AS bytes
        FROM content_chunks chunk WHERE chunk.content_id = request.attachment_id
    ) assembled
)) AS body
FROM verified_model_requests request
WHERE request.attachment_id IS NULL OR request.byte_length <= 256 * 1024;

-- A request field such as the model name cannot establish that a fragment
-- was submitted in a message. For the qualified chat request, locate a
-- single occurrence across the original text messages, including overlaps.
-- Other request shapes need a qualified resolver of their own.
CREATE FUNCTION unique_message_index(request_body text, fragment text)
RETURNS integer LANGUAGE plpgsql STABLE STRICT AS $$
DECLARE
    messages jsonb;
BEGIN
    -- Keep the cast out of the plan for invalid inputs. A SQL CASE can
    -- still plan a constant cast before evaluating pg_input_is_valid.
    IF NOT pg_input_is_valid(request_body, 'jsonb') THEN
        RETURN NULL;
    END IF;
    messages := request_body::jsonb -> 'messages';
    IF jsonb_typeof(messages) IS DISTINCT FROM 'array' THEN
        RETURN NULL;
    END IF;
    RETURN (WITH locations AS (
        SELECT (ordinality - 1)::integer AS message_index,
               value ->> 'content' AS content,
               strpos(value ->> 'content', fragment) AS first_at
        FROM jsonb_array_elements(messages) WITH ORDINALITY
        WHERE jsonb_typeof(value -> 'content') = 'string' AND fragment <> ''
    )
    SELECT min(message_index) FROM locations WHERE first_at > 0
    HAVING count(*) = 1 AND bool_and(strpos(substr(content, first_at + 1), fragment) = 0));
END;
$$;

-- The inbox, check, published explanation and verified-use projection must
-- agree on both field owners. Each caller applies its own authorized cut.
CREATE VIEW reviewable_write_sources AS
SELECT link.*, version.body AS stored_text, request.body AS request_body
FROM memory_write_extractions link
JOIN memory_version_content version ON version.position = link.write_position
   AND version.source_id = link.source_id AND version.version_id = link.version_id
JOIN reviewable_model_requests request ON request.position = link.extraction_position
WHERE version.body IS NOT NULL;
