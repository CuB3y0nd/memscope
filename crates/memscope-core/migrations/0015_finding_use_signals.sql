-- Queue evidence keys in the transaction that makes them visible. Resolve
-- and inspect their relationships after ingestion, in bounded batches.
CREATE TABLE finding_use_changes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_position bigint REFERENCES journal_events (position) ON DELETE CASCADE,
    finding_revision bigint REFERENCES finding_revisions (revision) ON DELETE CASCADE,
    after_position bigint NOT NULL DEFAULT 0,
    through bigint,
    CHECK (num_nonnulls(event_position, finding_revision) >= 1)
);

CREATE INDEX finding_use_changes_by_event ON finding_use_changes (event_position);
CREATE INDEX finding_use_changes_by_finding ON finding_use_changes (finding_revision);

-- The witness fixes one verified submission of the reviewed version. This
-- record carries evidence identity only. Model dispatch requires its own grant.
CREATE TABLE finding_use_signals (
    finding_revision bigint PRIMARY KEY REFERENCES finding_revisions (revision) ON DELETE CASCADE,
    context_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    retrieval_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    memory_index bigint NOT NULL CHECK (memory_index >= 0),
    recall_slot integer NOT NULL CHECK (recall_slot >= 0)
);

CREATE INDEX finding_use_signals_by_context ON finding_use_signals (context_position);
CREATE INDEX finding_use_signals_by_recall ON finding_use_signals (retrieval_position);

-- Index only reported write keys here. The worker verifies the actual recall
-- slot, version and value before it can treat a reported key as evidence.
CREATE TABLE recall_write_references (
    source_id text NOT NULL,
    write_event_id text NOT NULL,
    retrieval_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    PRIMARY KEY (source_id, write_event_id, retrieval_position)
);
CREATE INDEX recall_write_references_by_retrieval ON recall_write_references (retrieval_position);
CREATE INDEX check_registrations_by_subject ON check_registrations (source_id, event_id);

CREATE FUNCTION enqueue_finding_use_observation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.observation #>> '{payload,kind}' = 'retrieval' THEN
        INSERT INTO recall_write_references (source_id, write_event_id, retrieval_position)
        SELECT NEW.source_id, hit ->> 'mutation_event_id', NEW.position
        FROM jsonb_array_elements(NEW.observation #> '{payload,hits}') hit
        WHERE hit ->> 'mutation_event_id' IS NOT NULL
        ON CONFLICT DO NOTHING;
    END IF;
    INSERT INTO finding_use_changes (event_position) VALUES (NEW.position);
    RETURN NULL;
END
$$;

CREATE TRIGGER enqueue_context_with_memory
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'context_use'
      AND NEW.observation #>> '{payload,mapping_coverage}' = 'complete'
      AND NEW.observation #> '{payload,memories}' <> '[]'::jsonb)
EXECUTE FUNCTION enqueue_finding_use_observation();

CREATE TRIGGER enqueue_recall_with_version_reference
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'retrieval'
      AND jsonb_path_exists(NEW.observation #> '{payload,hits}',
                            '$[*].mutation_event_id ? (@.type() == "string")'))
EXECUTE FUNCTION enqueue_finding_use_observation();

CREATE FUNCTION enqueue_finding_use_request() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO finding_use_changes (event_position)
    SELECT e.position FROM content_refs owner
    JOIN journal_events e USING (source_id, event_id)
    WHERE owner.content_id = NEW.content_id AND owner.field = 'model_request'
        AND e.observation #>> '{payload,kind}' = 'context_use'
        AND e.observation #>> '{payload,mapping_coverage}' = 'complete';
    RETURN NULL;
END
$$;

CREATE TRIGGER enqueue_verified_finding_use_request
AFTER UPDATE OF verified ON content_objects FOR EACH ROW
WHEN (NEW.verified AND NOT OLD.verified AND NEW.source_complete)
EXECUTE FUNCTION enqueue_finding_use_request();

CREATE FUNCTION enqueue_finding_use_review() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM check_registrations r
        JOIN rule_bindings b ON b.rule_id = r.rule_id
        WHERE r.registration_id = NEW.finding_id AND b.registered_check = 'source_fidelity'
    ) THEN
        INSERT INTO finding_use_changes (finding_revision) VALUES (NEW.revision);
    END IF;
    RETURN NULL;
END
$$;

CREATE TRIGGER enqueue_finding_use_review
AFTER INSERT ON finding_revisions FOR EACH ROW EXECUTE FUNCTION enqueue_finding_use_review();
