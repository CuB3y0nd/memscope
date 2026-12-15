CREATE TABLE journal_cursor (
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

CREATE INDEX journal_events_by_run
    ON journal_events (run_id, position)
    WHERE run_id IS NOT NULL;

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

-- Resolve original recall positions without filling unknowns from current state.
CREATE FUNCTION resolve_recall_slots(recall_source text, recall_position bigint, hits jsonb, first_slot bigint, knowledge_boundary bigint)
RETURNS TABLE (ordinality bigint, native_id text, body text, version_id text)
LANGUAGE sql STABLE
AS $$
    SELECT hit.ordinality, hit.value ->> 'native_id', hit.value ->> 'text', version.version_id
      FROM jsonb_array_elements(hits) WITH ORDINALITY AS hit(value, ordinality)
      LEFT JOIN journal_events capture
        ON capture.source_id = recall_source
       AND capture.event_id = hit.value ->> 'mutation_event_id'
       AND capture.observation #>> '{payload,kind}' = 'mutation'
      LEFT JOIN memory_version_content version
        ON version.source_id = capture.source_id
       AND version.position = capture.position
       AND version.native_id = hit.value ->> 'native_id'
       AND (version.body = hit.value ->> 'text' OR EXISTS (
            SELECT 1 FROM retained_version_links link
             WHERE link.capture_position = version.position
               AND link.consumer_position = recall_position
               AND link.slot = first_slot + hit.ordinality - 1
       ))
       AND (knowledge_boundary IS NULL OR version.position <= knowledge_boundary)
$$;

CREATE VIEW verified_version_transitions AS
SELECT later.source_id, later.position, earlier.observed_version_id AS previous_version_id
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
 WHERE later.observation #> '{payload,native_write,previous}' IS NOT NULL
   AND NOT EXISTS (
       SELECT 1
         FROM journal_events intervening
        WHERE intervening.source_id = later.source_id
          AND intervening.observation #>> '{payload,native_id}' = later.observation #>> '{payload,native_id}'
          AND intervening.observation #> '{payload,native_write}' IS NOT NULL
          AND (intervening.observation #>> '{payload,native_write,position}')::numeric
              > (earlier.observation #>> '{payload,native_write,position}')::numeric
          AND (intervening.observation #>> '{payload,native_write,position}')::numeric
              < (later.observation #>> '{payload,native_write,position}')::numeric
   );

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
        SELECT capture.position, recall.position, hit.ordinality - 1
          FROM journal_events recall
         CROSS JOIN LATERAL resolve_recall_slots(recall.source_id, recall.position,
             recall.observation #> '{payload,hits}', 0, NULL) hit
         WHERE recall.source_id = capture.source_id
           AND recall.observation #>> '{payload,kind}' = 'retrieval'
           AND recall.observation #> '{payload,hits}' @> jsonb_build_array(
               jsonb_build_object('mutation_event_id', capture.event_id))
           AND hit.version_id = capture.observed_version_id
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
