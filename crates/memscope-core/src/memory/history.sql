WITH history AS (
    SELECT v.position, v.source_id, v.version_id, v.native_id, v.body AS text,
           capture.event_id AS captured_by,
           capture.observation #> '{payload,native_times}' AS native_times,
           CASE WHEN transition.previous_position <= $4
                     AND (transition.blocked_at IS NULL OR transition.blocked_at > $4)
                THEN transition.previous_version_id
           END AS previous_version_id,
           capture.observation #>> '{payload,native_write,position}' AS native_position,
           (capture.observation #> '{payload,native_write,position}') IS NOT NULL AS has_native_order,
           capture.operation_id,
           operation.event_id AS operation_event_id,
           operation.observation #> '{payload,name}' AS operation_name
      FROM memory_version_content v
      JOIN journal_events capture
        ON capture.source_id = v.source_id AND capture.position = v.position
      LEFT JOIN native_version_transition_candidates transition
        ON transition.source_id = v.source_id AND transition.position = v.position
      LEFT JOIN LATERAL (
          SELECT operation.event_id, operation.observation
            FROM journal_events operation
           WHERE operation.source_id = v.source_id
             AND operation.operation_id = capture.operation_id
             AND operation.observation #>> '{payload,kind}' = 'operation'
             AND operation.position <= $4
           ORDER BY operation.position DESC LIMIT 1
      ) operation ON true
     WHERE v.source_id = $1 AND v.native_id = $2 AND v.position <= $4
), ordered AS (
    SELECT history.*, row_number() OVER (
        ORDER BY CASE WHEN $3 = 'native' THEN native_position::numeric END DESC NULLS LAST,
                 position DESC
    ) AS sequence
    FROM history
)
SELECT * FROM ordered
 WHERE ($5::bigint IS NULL OR sequence > $5)
 ORDER BY sequence
 LIMIT $6
