CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE journal_cursor (
    -- Registered source names may legitimately recur on separate deployments.
    identity uuid NOT NULL DEFAULT gen_random_uuid(),
    singleton boolean PRIMARY KEY CHECK (singleton),
    position bigint NOT NULL CHECK (position >= 0)
);

INSERT INTO journal_cursor (singleton, position) VALUES (true, 0);

CREATE TABLE journal_sources (
    kind text PRIMARY KEY CHECK (kind IN ('backend', 'execution')),
    source_id text NOT NULL UNIQUE CHECK (source_id <> ''),
    connection_confirmed boolean NOT NULL DEFAULT false,
    backend_profile jsonb CHECK (backend_profile IS NULL OR kind = 'backend'),
    native_write_scope text,
    native_write_lifecycle text,
    authentication_issuer text,
    authentication_method text,
    trusted_change_subject text CHECK (trusted_change_subject IS NULL OR
        (kind = 'execution' AND authentication_issuer IS NOT NULL AND authentication_method IS NOT NULL)),
    complete_context_mapping boolean NOT NULL DEFAULT false CHECK (NOT complete_context_mapping OR kind = 'execution'),
    CHECK ((native_write_scope IS NULL AND native_write_lifecycle IS NULL)
        OR (kind = 'backend' AND native_write_scope IS NOT NULL AND native_write_lifecycle IS NOT NULL)),
    CHECK ((authentication_issuer IS NULL AND authentication_method IS NULL)
        OR (kind = 'execution' AND authentication_issuer IS NOT NULL AND authentication_method IS NOT NULL))
);

-- A database is provisioned for one Target and one execution scope. Both
-- registered sources use the session established by the first observed event.
CREATE TABLE run_bindings (
    run_id text PRIMARY KEY,
    session_id text NOT NULL CHECK (session_id <> ''),
    UNIQUE (run_id, session_id)
);

CREATE TABLE journal_events (
    position bigint PRIMARY KEY,
    source_id text NOT NULL REFERENCES journal_sources (source_id),
    event_id text NOT NULL,
    observation jsonb NOT NULL,
    observed_version_id text,
    run_id text GENERATED ALWAYS AS (observation ->> 'run_id') STORED,
    session_id text GENERATED ALWAYS AS (observation ->> 'session_id') STORED,
    producer_id text GENERATED ALWAYS AS (observation ->> 'producer_id') STORED,
    producer_epoch text GENERATED ALWAYS AS (observation ->> 'producer_epoch') STORED,
    producer_sequence bigint GENERATED ALWAYS AS ((observation ->> 'sequence')::bigint) STORED,
    operation_id text GENERATED ALWAYS AS (observation ->> 'operation_id') STORED,
    received_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((observed_version_id IS NOT NULL) = (
        (observation #>> '{payload,kind}' = 'state_observed'
            AND observation #>> '{payload,native_id}' IS NOT NULL)
        OR (observation #>> '{payload,kind}' = 'mutation'
            AND observation #>> '{payload,change}' = 'write')
    )),
    UNIQUE (source_id, event_id),
    FOREIGN KEY (run_id, session_id) REFERENCES run_bindings (run_id, session_id),
    CHECK (observation #>> '{payload,kind}' NOT IN ('task_started', 'context_use', 'task_result')
        OR run_id IS NOT NULL),
    CHECK (observation #>> '{payload,kind}' <> 'context_use'
        OR observation #>> '{payload,invocation_id}' IS NOT NULL)
);

CREATE UNIQUE INDEX journal_run_boundaries
    ON journal_events (source_id, run_id, (observation #>> '{payload,kind}'))
    WHERE observation #>> '{payload,kind}' IN ('task_started', 'task_result');

CREATE UNIQUE INDEX journal_snapshot_inventories
    ON journal_events (source_id, (observation #>> '{payload,snapshot,native_scope}'),
        (observation #>> '{payload,snapshot,scope_lifecycle}'), (observation #>> '{payload,snapshot,through}'))
    WHERE observation #>> '{payload,kind}' = 'state_observed' AND observation #> '{payload,members}' IS NOT NULL;

CREATE UNIQUE INDEX journal_run_invocations
    ON journal_events (source_id, (observation #>> '{payload,invocation_id}'))
    WHERE observation #>> '{payload,kind}' = 'context_use';

CREATE INDEX journal_run_contexts
    ON journal_events (source_id, run_id, position DESC)
    WHERE observation #>> '{payload,kind}' = 'context_use';

CREATE INDEX journal_recall_searches_by_run
    ON journal_events (source_id, run_id, (observation ->> 'session_id'), position DESC)
    WHERE observation #>> '{payload,kind}' = 'retrieval';

CREATE UNIQUE INDEX journal_operation
    ON journal_events (source_id, operation_id, (observation #>> '{payload,name}'))
    WHERE observation #>> '{payload,kind}' = 'operation';

CREATE INDEX journal_operation_writes
    ON journal_events (source_id, operation_id, position)
    WHERE observed_version_id IS NOT NULL AND operation_id IS NOT NULL;

CREATE INDEX journal_deletions_by_identity
    ON journal_events (source_id, (observation #>> '{payload,native_id}'), position DESC)
    WHERE observation #>> '{payload,kind}' = 'mutation'
      AND observation #>> '{payload,change}' = 'delete';

CREATE INDEX journal_state_by_identity
    ON journal_events (source_id, (observation #>> '{payload,native_id}'), position)
    WHERE observation #>> '{payload,kind}' IN ('mutation', 'state_observed');

CREATE INDEX journal_scoped_native_writes ON journal_events (
    source_id, (observation #>> '{payload,native_write,scope_lifecycle}'),
    ((observation #>> '{payload,native_write,position}')::numeric)
) WHERE (observation #>> '{payload,native_write,user_scope}') IS NOT NULL;

CREATE UNIQUE INDEX journal_producer_sequences
    ON journal_events (source_id, producer_id, producer_epoch, producer_sequence)
    WHERE producer_sequence IS NOT NULL;

-- Coverage shares the read cut without adding synthetic observations.
CREATE TABLE journal_capture_gaps (
    position bigint PRIMARY KEY,
    source_id text NOT NULL REFERENCES journal_sources (source_id),
    gap_id text NOT NULL,
    report jsonb NOT NULL,
    producer_id text GENERATED ALWAYS AS (report ->> 'producer_id') STORED NOT NULL,
    producer_epoch text GENERATED ALWAYS AS (report ->> 'producer_epoch') STORED NOT NULL,
    first_sequence bigint GENERATED ALWAYS AS ((report ->> 'first_sequence')::bigint) STORED NOT NULL,
    last_sequence bigint GENERATED ALWAYS AS ((report ->> 'last_sequence')::bigint) STORED NOT NULL,
    definite boolean GENERATED ALWAYS AS (report ->> 'reason' <> 'acknowledgement_unconfirmed') STORED NOT NULL,
    CHECK (first_sequence >= 0 AND last_sequence >= first_sequence),
    UNIQUE (source_id, gap_id)
);

CREATE INDEX journal_capture_gaps_by_source ON journal_capture_gaps (source_id, position DESC);
CREATE INDEX journal_capture_gaps_by_stream
    ON journal_capture_gaps (source_id, producer_id, producer_epoch, first_sequence, last_sequence);
CREATE INDEX journal_definite_gaps_by_source
    ON journal_capture_gaps (source_id, position DESC) WHERE definite;

CREATE UNIQUE INDEX journal_native_write_positions
    ON journal_events (
        source_id,
        (observation #>> '{payload,native_id}'),
        ((observation #>> '{payload,native_write,position}')::numeric)
    )
    WHERE observation #> '{payload,native_write}' IS NOT NULL;

CREATE INDEX journal_native_write_successors
    ON journal_events (source_id, (observation #>> '{payload,native_write,previous,event_id}'))
    WHERE observation #> '{payload,native_write,previous}' IS NOT NULL;

CREATE TABLE memory_versions (
    source_id text NOT NULL,
    version_id text NOT NULL,
    position bigint NOT NULL UNIQUE REFERENCES journal_events (position),
    native_id text NOT NULL,
    PRIMARY KEY (source_id, version_id)
);

CREATE INDEX memory_versions_by_native_id
    ON memory_versions (source_id, native_id, version_id);

CREATE TABLE content_objects (
    content_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    byte_length bigint NOT NULL,
    chunk_count bigint NOT NULL CHECK (chunk_count BETWEEN 1 AND 4294967295),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    source_complete boolean NOT NULL,
    received_chunks bigint NOT NULL DEFAULT 0 CHECK (received_chunks >= 0),
    received_bytes bigint NOT NULL DEFAULT 0 CHECK (received_bytes >= 0),
    verified boolean NOT NULL DEFAULT false,
    -- A version has one bounded, searchable body. Streamed attachments use chunks.
    memory_body text,
    CHECK (memory_body IS NULL OR (source_complete AND verified AND chunk_count = 1
           AND byte_length = octet_length(memory_body)
           AND sha256 = encode(sha256(convert_to(memory_body, 'UTF8')), 'hex'))),
    CHECK (byte_length BETWEEN chunk_count AND chunk_count * 8192),
    CHECK (received_chunks <= chunk_count AND received_bytes <= byte_length),
    CHECK (NOT verified OR (received_chunks = chunk_count AND received_bytes = byte_length))
);

CREATE TABLE content_refs (
    source_id text NOT NULL,
    event_id text NOT NULL,
    field text NOT NULL CHECK (field IN (
        'memory_body', 'task_output', 'tool_output', 'model_request', 'model_response', 'extraction_new_messages',
        'extraction_recent_messages', 'extraction_existing_memories', 'extraction_response'
    )),
    content_id bigint NOT NULL UNIQUE REFERENCES content_objects (content_id),
    PRIMARY KEY (source_id, event_id, field),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id)
);

CREATE TABLE content_chunks (
    content_id bigint NOT NULL REFERENCES content_objects (content_id),
    chunk_index bigint NOT NULL CHECK (chunk_index BETWEEN 0 AND 4294967294),
    bytes bytea NOT NULL CHECK (octet_length(bytes) BETWEEN 1 AND 8192),
    PRIMARY KEY (content_id, chunk_index)
);

-- Rebuilding a projection never copies text or assigns a new content owner.
CREATE VIEW memory_version_content AS
SELECT v.*, o.memory_body AS body
  FROM memory_versions v
  JOIN journal_events e USING (source_id, position)
  LEFT JOIN content_refs r ON r.source_id = e.source_id AND r.event_id = e.event_id
                          AND r.field = 'memory_body'
  LEFT JOIN content_objects o ON o.content_id = r.content_id;

-- Keep only already verified slot identities when an offline maintenance
-- operation releases a body but retains both authorized endpoints. Journal
-- positions survive projection rebuilds. No copy or digest of the text remains.
CREATE TABLE retained_version_links (
    capture_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    consumer_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    slot bigint NOT NULL CHECK (slot >= 0),
    PRIMARY KEY (capture_position, consumer_position, slot)
);
CREATE INDEX retained_version_links_by_consumer ON retained_version_links (consumer_position);

-- Project the small lookup key of each qualified hit. Rebuild from the
-- immutable return slots, including duplicates. Keep bodies under their
-- original field owners. Neither arrival order nor this index proves a link.
CREATE FUNCTION reported_recall_revisions(event jsonb)
RETURNS TABLE (slot integer, native_id text, native_position numeric)
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT (hit.ordinality - 1)::integer, hit.value ->> 'native_id',
           (hit.value #>> '{native_revision,position}')::numeric
    FROM jsonb_array_elements(event #> '{payload,hits}') WITH ORDINALITY hit
    WHERE hit.value #>> '{native_revision,position}' IS NOT NULL
$$;

CREATE TABLE recall_revisions (
    retrieval_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    slot integer NOT NULL CHECK (slot >= 0),
    source_id text NOT NULL,
    native_id text NOT NULL,
    native_position numeric(20, 0) NOT NULL,
    PRIMARY KEY (retrieval_position, slot)
);

CREATE INDEX recall_revisions_by_commit
    ON recall_revisions (source_id, native_id, native_position, retrieval_position);

CREATE FUNCTION index_recall_revisions() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO recall_revisions
    SELECT NEW.position, slot, NEW.source_id, native_id, native_position
    FROM reported_recall_revisions(NEW.observation);
    RETURN NULL;
END
$$;

CREATE TRIGGER index_reported_revisions
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'retrieval'
      AND jsonb_path_exists(NEW.observation #> '{payload,hits}',
                            '$[*].native_revision.position'))
EXECUTE FUNCTION index_recall_revisions();

-- Index distinct native revisions per request only for qualified sources.
-- The execution hook can arrive first. A missing revision is a candidate
-- for later verification, never a wildcard granting a version match.
-- The point lookup uses the original recall event and slot. Neither table
-- copies bodies or needs a synchronous scan when late evidence arrives.
CREATE FUNCTION reported_context_keys(event jsonb)
RETURNS TABLE (source_id text, native_id text, native_position numeric)
LANGUAGE sql STABLE STRICT AS $$
    SELECT DISTINCT origin.value ->> 'source_id', origin.value ->> 'native_id', (
        SELECT receipt.native_position
        FROM journal_events recall
        JOIN recall_revisions receipt ON receipt.retrieval_position = recall.position
            AND receipt.slot = (origin.value ->> 'position')::integer
        WHERE recall.source_id = origin.value ->> 'source_id' AND recall.event_id = origin.value ->> 'event_id'
    )
    FROM jsonb_path_query(event, '$.payload.memories[*].sources[*]') origin(value)
    WHERE origin.value ->> 'source_id' = (
        SELECT backend.source_id FROM journal_sources backend
        WHERE backend.kind = 'backend' AND backend.backend_profile -> 'observations' ? 'recall_revision'
    )
$$;

CREATE TABLE context_memory_keys (
    source_id text NOT NULL,
    native_id text NOT NULL,
    native_position numeric(20, 0),
    context_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    CONSTRAINT context_memory_lookup UNIQUE NULLS NOT DISTINCT (source_id, native_id, native_position, context_position)
);

CREATE FUNCTION index_context_memory_keys() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO context_memory_keys
    SELECT source_id, native_id, native_position, NEW.position
    FROM reported_context_keys(NEW.observation);
    RETURN NULL;
END
$$;

CREATE TRIGGER index_context_memory_references
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'context_use'
      AND NEW.observation #> '{payload,memories}' <> '[]'::jsonb)
EXECUTE FUNCTION index_context_memory_keys();

-- The deployment certifies that native positions identify completed writes
-- in this storage lifetime. Check the original slot and both receipts again
-- even when using the reverse index. Callers bound both positions at read time.
CREATE VIEW verified_recall_versions AS
SELECT key.source_id, key.retrieval_position, key.slot, version.version_id,
       capture.position AS write_position, capture.event_id AS write_event_id
FROM recall_revisions key
JOIN journal_sources backend ON backend.source_id = key.source_id AND backend.kind = 'backend'
    AND backend.backend_profile -> 'observations' ? 'recall_revision'
-- Bound verification to the indexed slot even for reverse reads by commit.
CROSS JOIN LATERAL (
    SELECT recall.observation #> '{payload,hits}' -> key.slot AS value
      FROM journal_events recall
     WHERE recall.source_id = key.source_id AND recall.position = key.retrieval_position
       AND recall.observation #>> '{payload,kind}' = 'retrieval'
     LIMIT 1
) hit
JOIN journal_events capture ON capture.source_id = key.source_id
    AND capture.observation #>> '{payload,kind}' = 'mutation'
    AND capture.observation #>> '{payload,change}' = 'write'
    AND capture.observation #>> '{payload,native_id}' = key.native_id
    AND capture.observation #> '{payload,native_write}' IS NOT NULL
    AND (capture.observation #>> '{payload,native_write,position}')::numeric = key.native_position
    AND capture.observation #>> '{payload,native_write,native_scope}' = backend.native_write_scope
    AND capture.observation #>> '{payload,native_write,scope_lifecycle}' = backend.native_write_lifecycle
JOIN memory_version_content version ON version.source_id = key.source_id
    AND version.position = capture.position AND version.native_id = key.native_id
WHERE hit.value ->> 'native_id' = key.native_id
  AND hit.value #>> '{native_revision,native_scope}' = backend.native_write_scope
  AND hit.value #>> '{native_revision,scope_lifecycle}' = backend.native_write_lifecycle
  AND hit.value #>> '{native_revision,position}' = capture.observation #>> '{payload,native_write,position}'
  AND (version.body = hit.value ->> 'text' OR EXISTS (
      SELECT 1 FROM retained_version_links retained
       WHERE retained.capture_position = capture.position
         AND retained.consumer_position = key.retrieval_position
         AND retained.slot = key.slot
  ));

-- Preserve every original occurrence. A missing or late proof cannot remove a hit.
CREATE VIEW recall_slots AS
SELECT recall.source_id, recall.event_id, recall.position AS retrieval_position,
       recall.run_id, recall.session_id, (hit.ordinality - 1)::integer AS slot,
       hit.value ->> 'native_id' AS native_id, hit.value ->> 'text' AS body,
       resolved.version_id, resolved.write_position
FROM journal_events recall
CROSS JOIN LATERAL jsonb_array_elements(recall.observation #> '{payload,hits}')
    WITH ORDINALITY AS hit(value, ordinality)
LEFT JOIN verified_recall_versions resolved ON resolved.retrieval_position = recall.position
    AND resolved.slot = hit.ordinality - 1
WHERE recall.observation #>> '{payload,kind}' = 'retrieval';

CREATE VIEW trusted_change_notices AS
SELECT notice.position, notice.event_id, notice.source_id, notice.run_id, notice.session_id,
       CASE WHEN notice.observation #>> '{payload,input,status}' = 'available'
            THEN notice.observation #>> '{payload,input,text}' END AS text
  FROM journal_sources authority
  JOIN journal_events notice ON notice.source_id = authority.source_id
 WHERE authority.kind = 'execution'
   AND notice.observation #>> '{payload,kind}' = 'task_started'
   AND notice.observation #>> '{authentication,principal,issuer}' = authority.authentication_issuer
   AND notice.observation #>> '{authentication,method}' = authority.authentication_method
   AND notice.observation #>> '{authentication,principal,subject}' = authority.trusted_change_subject;

CREATE VIEW native_version_transition_candidates AS
SELECT later.source_id, later.position, earlier.observed_version_id AS previous_version_id,
       earlier.position AS previous_position,
       LEAST(
           (SELECT min(intervening.position)
              FROM journal_events intervening
             WHERE intervening.source_id = later.source_id
               AND intervening.observation #>> '{payload,native_id}' = later.observation #>> '{payload,native_id}'
               AND intervening.observation #> '{payload,native_write}' IS NOT NULL
               AND (intervening.observation #>> '{payload,native_write,position}')::numeric
                   > (earlier.observation #>> '{payload,native_write,position}')::numeric
               AND (intervening.observation #>> '{payload,native_write,position}')::numeric
                   < (later.observation #>> '{payload,native_write,position}')::numeric),
           -- Deletions can lack a comparable native receipt. An intervening
           -- observed deletion makes continuity unsafe to infer.
           (SELECT min(deletion.position)
              FROM journal_events deletion
             WHERE deletion.source_id = later.source_id
               AND deletion.observation #>> '{payload,native_id}' = later.observation #>> '{payload,native_id}'
               AND deletion.observation #>> '{payload,kind}' = 'mutation'
               AND deletion.observation #>> '{payload,change}' = 'delete'
               AND (deletion.position BETWEEN LEAST(later.position, earlier.position)
                       AND GREATEST(later.position, earlier.position)
                   OR (deletion.producer_id = earlier.producer_id
                       AND deletion.producer_id = later.producer_id
                       AND deletion.producer_epoch = earlier.producer_epoch
                       AND deletion.producer_epoch = later.producer_epoch
                       AND deletion.producer_sequence > earlier.producer_sequence
                       AND deletion.producer_sequence < later.producer_sequence)))
       ) AS blocked_at
  FROM journal_events later
  JOIN journal_events earlier
    ON earlier.source_id = later.source_id
   AND earlier.event_id = later.observation #>> '{payload,native_write,previous,event_id}'
   AND earlier.observation #>> '{payload,native_id}' = later.observation #>> '{payload,native_id}'
   AND earlier.observation #>> '{payload,native_write,native_scope}'
       = later.observation #>> '{payload,native_write,native_scope}'
   AND earlier.observation #>> '{payload,native_write,scope_lifecycle}'
       = later.observation #>> '{payload,native_write,scope_lifecycle}'
   AND earlier.observation #>> '{payload,native_write,position}'
       = later.observation #>> '{payload,native_write,previous,position}'
  JOIN memory_version_content prior ON prior.position = earlier.position
   AND (prior.body = later.observation #>> '{payload,native_write,previous,text}'
        OR EXISTS (SELECT 1 FROM retained_version_links link
                    WHERE link.capture_position = earlier.position
                      AND link.consumer_position = later.position AND link.slot = 0))
 WHERE later.observation #> '{payload,native_write,previous}' IS NOT NULL;

CREATE VIEW verified_version_transitions AS
SELECT source_id, position, previous_version_id
  FROM native_version_transition_candidates WHERE blocked_at IS NULL;

-- A creation requires positive evidence of the native additive operation.
-- An update without a verified predecessor never qualifies as a creation.
CREATE VIEW state_transition_evidence AS
WITH writes AS (
    SELECT edge.source_id, edge.position, edge.previous_position,
           edge.previous_version_id, edge.blocked_at, earlier.event_id AS earlier_event
      FROM native_version_transition_candidates edge
      JOIN journal_events earlier ON earlier.position = edge.previous_position
    UNION ALL
    SELECT created.source_id, created.position, NULL::bigint,
           NULL::text, NULL::bigint, NULL::text
      FROM journal_events created
     WHERE created.observation #>> '{payload,kind}' = 'mutation'
       AND created.observation #>> '{payload,change}' = 'write'
       AND created.observation #>> '{payload,native_write,update}' = 'false'
       AND created.observation #> '{payload,native_write,previous}' IS NULL
)
SELECT write.source_id, write.event_id, write.position, edge.previous_position,
       edge.previous_version_id, edge.blocked_at, edge.earlier_event,
       notice.source_id AS notice_source, notice.event_id AS notice_event,
       notice.position AS notice_position, notice.text AS notice
  FROM writes edge
  JOIN journal_events write ON write.position = edge.position
  JOIN trusted_change_notices notice ON notice.run_id = write.run_id
   AND notice.session_id = write.session_id;

-- Every consumer qualifies the same immutable notice and native relationship.
-- The authorization evidence excludes ambiguous notices at that knowledge cut.
-- A later creation can leave a distinct, now obsolete record active.
-- A dense run of singleton native receipts proves continuity at that commit.
-- Missing receipts may hide a delete, replacement, or policy mutation.
CREATE FUNCTION retirement_candidates_at(change_position bigint, through_position bigint)
RETURNS SETOF state_transition_evidence LANGUAGE sql STABLE AS $$
    WITH change AS MATERIALIZED (
        SELECT edge.*,
               write.observation #>> '{payload,native_write,native_scope}' AS native_scope,
               write.observation #>> '{payload,native_write,scope_lifecycle}' AS lifecycle,
               write.observation #>> '{payload,native_write,user_scope}' AS user_scope,
               (write.observation #>> '{payload,native_write,position}')::numeric AS receipt
          FROM state_transition_evidence edge
          JOIN journal_events write ON write.position = edge.position
          JOIN journal_sources backend ON backend.source_id = edge.source_id
         WHERE edge.position = change_position AND edge.position <= through_position
           AND edge.notice_position <= through_position
           AND edge.previous_position IS NULL
           AND octet_length(edge.notice) BETWEEN 1 AND 4096
           AND write.observation #>> '{payload,native_write,native_scope}' = backend.native_write_scope
           AND write.observation #>> '{payload,native_write,scope_lifecycle}' = backend.native_write_lifecycle
           AND write.observation #>> '{payload,native_write,user_scope}' IS NOT NULL
           AND EXISTS (
               SELECT FROM journal_events completion
               WHERE completion.source_id = edge.notice_source AND completion.run_id = write.run_id
                 AND completion.session_id = write.session_id AND completion.position <= through_position
                 AND completion.observation #>> '{payload,kind}' = 'task_result'
                 AND completion.observation #>> '{payload,outcome}' = 'completed'
           )
           AND NOT EXISTS (
               SELECT FROM state_transition_evidence other
               WHERE other.position = edge.position AND other.notice_position <= through_position
                 AND other.notice_position <> edge.notice_position
           )
    ), recent AS MATERIALIZED (
        SELECT old.position, old.event_id, old.observation,
               (old.observation #>> '{payload,native_write,position}')::numeric AS receipt
          FROM change
          JOIN journal_events old ON old.source_id = change.source_id
           AND old.observation #>> '{payload,native_write,scope_lifecycle}' = change.lifecycle
           AND old.observation #>> '{payload,native_write,native_scope}' = change.native_scope
           AND old.observation #>> '{payload,native_write,user_scope}' IS NOT NULL
           AND (old.observation #>> '{payload,native_write,position}')::numeric
               BETWEEN change.receipt - 64 AND change.receipt - 1
           AND old.position <= through_position
    ), singletons AS (
        SELECT receipt FROM recent GROUP BY receipt HAVING count(*) = 1
    ), continuous AS MATERIALIZED (
        SELECT recent.*, row_number() OVER (ORDER BY recent.receipt DESC) AS distance
          FROM recent JOIN singletons USING (receipt)
    )
    SELECT change.source_id, old.event_id, old.position, NULL::bigint, NULL::text,
           NULL::bigint, NULL::text, change.notice_source, change.notice_event,
           change.notice_position, change.notice
      FROM change
      JOIN continuous old ON old.receipt = change.receipt - old.distance
      JOIN memory_version_content body ON body.position = old.position
     WHERE old.observation #>> '{payload,native_write,user_scope}' = change.user_scope
       AND word_similarity(body.body, change.notice) >= 0.25
       AND NOT EXISTS (
           SELECT FROM continuous newer
           WHERE newer.receipt > old.receipt AND newer.receipt >= change.receipt - newer.distance
             AND newer.observation #>> '{payload,native_id}' = body.native_id
       )
       AND NOT EXISTS (
           SELECT FROM journal_events later
           WHERE later.source_id = change.source_id
             AND later.observation #>> '{payload,native_id}' = body.native_id
             AND later.observation #>> '{payload,kind}' = 'mutation'
             AND later.position > old.position AND later.position <= through_position
       )
     ORDER BY word_similarity(body.body, change.notice) DESC, old.receipt DESC LIMIT 3
$$;

CREATE FUNCTION state_change_at(
    write_source text, write_event text, through_position bigint, basis_position bigint DEFAULT NULL
)
RETURNS SETOF state_transition_evidence LANGUAGE sql STABLE AS $$
    SELECT edge.* FROM state_transition_evidence edge
    WHERE basis_position IS NULL AND edge.source_id = write_source AND edge.event_id = write_event
      AND edge.position <= through_position AND edge.notice_position <= through_position
      AND (edge.previous_position IS NULL OR edge.previous_position <= through_position)
      AND (edge.blocked_at IS NULL OR edge.blocked_at > through_position)
      AND NOT EXISTS (
          SELECT FROM state_transition_evidence other
          WHERE other.source_id = write_source AND other.event_id = write_event
            AND other.notice_position <= through_position
            AND other.notice_position <> edge.notice_position
      )
    UNION ALL
    SELECT edge.* FROM retirement_candidates_at(basis_position, through_position) edge
    WHERE basis_position IS NOT NULL AND edge.source_id = write_source AND edge.event_id = write_event
$$;

-- Semantic review and protection require the same complete, bounded operands.
CREATE FUNCTION reviewable_state_change_at(
    write_source text, write_event text, through_position bigint, basis_position bigint DEFAULT NULL
)
RETURNS TABLE (earlier_event text, before_body text, after_body text,
               notice_source text, notice_event text, notice text)
LANGUAGE sql STABLE AS $$
    SELECT change.earlier_event, before.body, after.body,
           change.notice_source, change.notice_event, change.notice
      FROM state_change_at(write_source, write_event, through_position, basis_position) change
      LEFT JOIN memory_version_content before ON before.position = change.previous_position
      JOIN memory_version_content after ON after.position = change.position
     WHERE octet_length(change.notice) BETWEEN 1 AND 4096
       AND (change.previous_position IS NULL OR before.body IS NOT NULL)
       AND after.body IS NOT NULL
$$;

-- This runs only when an owner is explicitly removed, never on ordinary
-- native deletion. Preserve matches at that cut without resolving late claims
-- against a missing body or keeping any extra bytes for future comparisons.
CREATE FUNCTION retain_verified_links() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    capture journal_events%ROWTYPE;
BEGIN
    SELECT * INTO STRICT capture FROM journal_events
     WHERE source_id = OLD.source_id AND event_id = OLD.event_id;
    IF capture.observation #>> '{payload,kind}' = 'mutation' THEN
        INSERT INTO retained_version_links (capture_position, consumer_position, slot)
        SELECT capture.position, hit.retrieval_position, hit.slot
          FROM verified_recall_versions hit
         WHERE hit.source_id = capture.source_id AND hit.write_position = capture.position
        UNION ALL
        SELECT capture.position, transition.position, 0
          FROM verified_version_transitions transition
         WHERE transition.source_id = capture.source_id
           AND transition.previous_version_id = capture.observed_version_id;
    END IF;
    RETURN OLD;
END
$$;

CREATE TRIGGER preserve_links_on_body_release
BEFORE DELETE ON content_refs FOR EACH ROW
WHEN (OLD.field = 'memory_body') EXECUTE FUNCTION retain_verified_links();

-- Index retained text for literal Unicode caseless search in the Journal.
CREATE INDEX memory_body_by_search_text
    ON content_objects USING gin ((casefold(memory_body COLLATE pg_catalog.pg_unicode_fast)) gin_trgm_ops)
    WHERE memory_body IS NOT NULL;

-- An authorized task read selects only reports explicitly naming its run and session.
CREATE INDEX journal_capture_gaps_by_run
    ON journal_capture_gaps (source_id, (report ->> 'run_id'), (report ->> 'session_id'), position DESC);

-- For coverage status, skip acknowledgement-only reports even when their history is long.
CREATE INDEX journal_definite_capture_gaps_by_run
    ON journal_capture_gaps (source_id, (report ->> 'run_id'), (report ->> 'session_id'), position)
    WHERE definite;

-- Check whether a run had any observation at the requested Journal position.
CREATE INDEX journal_run_observations_by_position
    ON journal_events (run_id, position) WHERE run_id IS NOT NULL;

CREATE INDEX journal_task_entries_by_position
    ON journal_events (position DESC)
    WHERE run_id IS NOT NULL AND observation #>> '{payload,kind}' = 'task_started';
