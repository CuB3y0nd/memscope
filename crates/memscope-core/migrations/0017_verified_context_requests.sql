-- Keep request availability consistent across use admission and readback.
-- Only admission assembles a verified attachment, capped at 256 KiB.
CREATE VIEW verified_context_requests AS
SELECT context.position,
       context.observation #>> '{payload,request,text}' AS inline_body,
       request.content_id AS attachment_id
FROM journal_events context
LEFT JOIN content_refs owner ON owner.source_id = context.source_id AND owner.event_id = context.event_id
    AND owner.field = 'model_request' AND context.observation #>> '{payload,request,status}' = 'not_captured'
LEFT JOIN content_objects request ON request.content_id = owner.content_id
    AND request.source_complete AND request.verified AND request.byte_length <= 256 * 1024
WHERE context.observation #>> '{payload,kind}' = 'context_use'
  AND (
      (context.observation #>> '{payload,request,status}' = 'available'
       AND context.observation #>> '{payload,request,text}' IS NOT NULL)
      OR request.content_id IS NOT NULL
  );
