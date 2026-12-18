-- Compare many uses of one version with a rare historical version of
-- the same key. Short synthetic fields exercise Journal indexes only.
-- The HTTP suite covers real envelopes, visibility, late evidence and paging.
\echo Measuring :distribution version use across :size requests
SET LOCAL statement_timeout = '90s';
CREATE TEMP TABLE sample AS
SELECT n, CASE WHEN :'distribution' = 'popular' THEN 1 ELSE n END AS revision
FROM generate_series(1, :size) n;

INSERT INTO journal_sources(kind, source_id, native_write_scope, native_write_lifecycle, backend_profile)
VALUES ('backend', 'store', 'collection', 'test', '{"observations":["write","recall","recall_revision"]}'),
       ('execution', 'agent', NULL, NULL, NULL);

INSERT INTO journal_events(position, source_id, event_id, observation, observed_version_id)
SELECT n, 'store', 'write-' || n, jsonb_build_object('payload', jsonb_build_object(
    'kind', 'mutation', 'change', 'write', 'native_id', 'record',
    'native_write', jsonb_build_object('native_scope', 'collection', 'scope_lifecycle', 'test',
                                       'position', n::text))), 'version-' || n
FROM sample;

INSERT INTO memory_versions (source_id, version_id, position, native_id)
SELECT 'store', 'version-' || n, n, 'record' FROM sample;
INSERT INTO content_objects (byte_length, chunk_count, sha256, source_complete, received_chunks,
                             received_bytes, verified, memory_body)
SELECT length(body), 1, encode(sha256(convert_to(body, 'UTF8')), 'hex'),
       true, 1, length(body), true, body
FROM (SELECT 'observed text ' || n AS body FROM sample ORDER BY n) generated;
INSERT INTO content_refs SELECT 'store', 'write-' || n, 'memory_body', n FROM sample;
INSERT INTO run_bindings SELECT 'run-' || n, 'session' FROM sample;

\timing on
\echo Insert native searches
INSERT INTO journal_events(position, source_id, event_id, observation)
SELECT n + :size, 'store', 'retrieval-' || n,
       jsonb_build_object('session_id', 'session', 'run_id', 'run-' || n,
           'payload', jsonb_build_object('kind', 'retrieval', 'hits', jsonb_build_array(
               jsonb_build_object('native_id', 'record', 'text', 'observed text ' || revision,
                   'native_revision', jsonb_build_object('native_scope', 'collection',
                       'scope_lifecycle', 'test', 'position', revision::text)))))
FROM sample;
\echo Insert model contexts
INSERT INTO journal_events(position, source_id, event_id, observation)
SELECT n + 2 * :size, 'agent', 'context-' || n,
       jsonb_build_object('session_id', 'session', 'run_id', 'run-' || n,
           'payload', jsonb_build_object('kind', 'context_use', 'invocation_id', 'call-' || n,
               'memories', jsonb_build_array(jsonb_build_object('sources', jsonb_build_array(
                   jsonb_build_object('source_id', 'store', 'event_id', 'retrieval-' || n,
                                      'position', 0, 'native_id', 'record'))))))
FROM sample;
\timing off

UPDATE journal_cursor SET position = 3 * :size;
ANALYZE;
SELECT pg_total_relation_size('recall_revisions') AS recall_bytes,
       pg_total_relation_size('context_memory_keys') AS context_bytes;
