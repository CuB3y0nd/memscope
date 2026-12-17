-- Queue evidence keys in the transaction that makes them visible. Resolve
-- and inspect their relationships after ingestion, in bounded batches.
CREATE TABLE finding_use_changes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_position bigint REFERENCES journal_events (position) ON DELETE CASCADE,
    finding_revision bigint REFERENCES finding_revisions (revision) ON DELETE CASCADE,
    CHECK (num_nonnulls(event_position, finding_revision) = 1)
);

CREATE INDEX finding_use_changes_by_event ON finding_use_changes (event_position);
CREATE INDEX finding_use_changes_by_finding ON finding_use_changes (finding_revision);

-- The witness fixes one verified submission of the reviewed version. This
-- record carries evidence identity only. Model dispatch requires its own grant.
CREATE TABLE finding_use_signals (
    finding_revision bigint PRIMARY KEY REFERENCES finding_revisions (revision) ON DELETE CASCADE,
    context_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    recall_position bigint NOT NULL REFERENCES journal_events (position) ON DELETE CASCADE,
    memory_index bigint NOT NULL CHECK (memory_index >= 0),
    recall_slot integer NOT NULL CHECK (recall_slot >= 0)
);

CREATE INDEX finding_use_signals_by_context ON finding_use_signals (context_position);
CREATE INDEX finding_use_signals_by_recall ON finding_use_signals (recall_position);

CREATE FUNCTION enqueue_finding_use_observation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO finding_use_changes (event_position) VALUES (NEW.position);
    RETURN NULL;
END
$$;

CREATE TRIGGER enqueue_context_with_memory
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'context_use'
      AND NEW.observation #> '{payload,memories}' <> '[]'::jsonb)
EXECUTE FUNCTION enqueue_finding_use_observation();

CREATE TRIGGER enqueue_recall_with_version_reference
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'retrieval'
      AND jsonb_path_exists(NEW.observation #> '{payload,hits}',
                            '$[*].mutation_event_id ? (@.type() == "string")'))
EXECUTE FUNCTION enqueue_finding_use_observation();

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
