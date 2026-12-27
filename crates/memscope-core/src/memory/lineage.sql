-- Expand indexed neighbors of the anchor only. Read one extra hop in each
-- direction to distinguish a bounded view from an exhausted verified chain.
WITH RECURSIVE boundary AS (
    SELECT COALESCE($4::bigint, position) AS through
      FROM journal_cursor WHERE $4::bigint IS NULL OR $4 <= position
), anchor AS (
    SELECT version.position, boundary.through
      FROM memory_versions version CROSS JOIN boundary
     WHERE version.source_id = $1 AND version.version_id = $2
       AND ($3::text IS NULL OR version.native_id = $3)
       AND version.position <= boundary.through
), walk(position, through, direction, depth) AS (
    SELECT anchor.position, anchor.through, direction, 0
      FROM anchor CROSS JOIN (VALUES (-1), (1)) directions(direction)
    UNION ALL
    SELECT neighbor.position, walk.through, walk.direction, walk.depth + 1
      FROM walk
      CROSS JOIN LATERAL (
          SELECT transition.previous_position AS position
            FROM native_version_transition_candidates transition
           WHERE walk.direction = -1 AND transition.source_id = $1
             AND transition.position = walk.position
             AND transition.previous_position <= walk.through
             AND (transition.blocked_at IS NULL OR transition.blocked_at > walk.through)
          UNION ALL
          SELECT transition.position
            FROM journal_events origin
            JOIN journal_events successor ON successor.source_id = origin.source_id
             AND successor.observation #>> '{payload,native_write,previous,event_id}' = origin.event_id
             AND successor.observation #> '{payload,native_write,previous}' IS NOT NULL
            JOIN native_version_transition_candidates transition ON transition.position = successor.position
             AND transition.previous_position = origin.position AND transition.source_id = origin.source_id
           WHERE walk.direction = 1 AND origin.source_id = $1 AND origin.position = walk.position
             AND successor.position <= walk.through
             AND (transition.blocked_at IS NULL OR transition.blocked_at > walk.through)
      ) neighbor
     WHERE walk.depth <= $5
), visible AS (
    SELECT position, through, direction * depth AS offset_from_anchor
      FROM walk WHERE depth <= $5 AND (depth > 0 OR direction = 1)
), captures AS (
    SELECT visible.through, captured.observed_version_id AS version_id,
           jsonb_build_object('source_id', captured.source_id, 'event_id', captured.event_id) AS captured_by,
           captured.session_id, to_char(captured.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at,
           lag(captured.observed_version_id) OVER (ORDER BY offset_from_anchor) AS previous_version_id,
           offset_from_anchor,
           captured.observation #> '{payload,native_write,previous}' IS NOT NULL AS claims_predecessor
      FROM visible JOIN journal_events captured USING (position)
), limits AS (
    SELECT COALESCE(bool_or(direction = -1), false) AS has_earlier,
           count(*) > 0 AS limited
      FROM walk WHERE depth > $5
)
SELECT through, version_id, captured_by, session_id, received_at, previous_version_id, limited,
       claims_predecessor AND previous_version_id IS NULL AND NOT has_earlier AS unverified_predecessor
  FROM captures CROSS JOIN limits
 ORDER BY offset_from_anchor
