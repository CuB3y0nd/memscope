-- A global allocation sequence prevents a retired reference from being reused
-- after evidence erasure. A Finding identity comes from its logical registration.
CREATE TABLE finding_revisions (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    finding_id text NOT NULL REFERENCES check_registrations (registration_id) ON DELETE CASCADE,
    check_id text NOT NULL UNIQUE REFERENCES check_attempts (attempt_id) ON DELETE CASCADE
);

-- A changed input or newly qualified observation cannot inherit a historical verdict.
CREATE VIEW public_finding_revisions AS
SELECT f.finding_id, f.revision, a.result,
       b.revoked_at IS NULL AND a.input_revision IS NOT DISTINCT FROM (
           SELECT i.revision FROM check_inputs i
           WHERE i.approval_id = r.approval_id AND i.source_id = r.source_id
             AND i.event_id = r.event_id
           ORDER BY i.revision DESC LIMIT 1
       ) AND b.superseded_through IS NULL AND a.attempt_id = (
           SELECT latest.attempt_id FROM check_attempts latest
           WHERE latest.registration_id = a.registration_id
           ORDER BY latest.created_at DESC, latest.attempt_id DESC LIMIT 1
       ) AS current
FROM finding_revisions f JOIN check_attempts a ON a.attempt_id = f.check_id
JOIN check_registrations r USING (registration_id)
JOIN check_bindings b USING (approval_id)
WHERE NOT b.private;

-- The authenticated Workbench stream forwards only a payload-free wakeup after commit.
CREATE FUNCTION notify_finding_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('memscope_workbench_changed', '');
    RETURN NULL;
END
$$;

CREATE TRIGGER notify_finding_revision
AFTER INSERT OR DELETE ON finding_revisions FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();

CREATE TRIGGER notify_finding_check_revocation
AFTER UPDATE OF revoked_at ON check_bindings FOR EACH ROW
WHEN (NOT NEW.private AND OLD.revoked_at IS DISTINCT FROM NEW.revoked_at)
EXECUTE FUNCTION notify_finding_change();

CREATE FUNCTION notify_finding_input_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM check_registrations r JOIN check_bindings b USING (approval_id)
        JOIN check_attempts a USING (registration_id)
        WHERE NOT b.private AND a.result ->> 'outcome' IN ('violated', 'inconclusive')
          AND (r.approval_id, r.source_id, r.event_id) = (
            COALESCE(NEW.approval_id, OLD.approval_id),
            COALESCE(NEW.source_id, OLD.source_id),
            COALESCE(NEW.event_id, OLD.event_id)
        )
    ) THEN
        PERFORM pg_notify('memscope_workbench_changed', '');
    END IF;
    RETURN NULL;
END
$$;

CREATE TRIGGER notify_finding_input
AFTER INSERT OR DELETE ON check_inputs FOR EACH ROW
EXECUTE FUNCTION notify_finding_input_change();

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

CREATE INDEX check_registrations_by_subject ON check_registrations (source_id, event_id);
CREATE INDEX check_registrations_by_basis ON check_registrations (basis_position)
    WHERE basis_position IS NOT NULL;

CREATE FUNCTION enqueue_finding_use_observation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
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

CREATE TRIGGER enqueue_recall_with_revision
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'retrieval'
      AND jsonb_path_exists(NEW.observation #> '{payload,hits}',
                            '$[*].native_revision.position'))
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
        JOIN check_bindings b ON b.approval_id = r.approval_id
        WHERE r.registration_id = NEW.finding_id AND b.registered_check IN ('source_fidelity', 'state_transition')
    ) THEN
        INSERT INTO finding_use_changes (finding_revision) VALUES (NEW.revision);
    END IF;
    RETURN NULL;
END
$$;

CREATE TRIGGER enqueue_finding_use_review
AFTER INSERT ON finding_revisions FOR EACH ROW EXECUTE FUNCTION enqueue_finding_use_review();

-- Both admission and readback require the current approved revision and
-- retained inputs of the review. Keep the original check cut separate.
CREATE VIEW current_reviewed_memory_writes AS
SELECT f.revision AS finding_revision, provenance.source_id, provenance.version_id, checked.through
FROM public_finding_revisions f
JOIN finding_revisions review ON review.revision = f.revision
JOIN check_attempts checked ON checked.attempt_id = review.check_id
JOIN check_registrations r ON r.registration_id = f.finding_id
JOIN check_bindings b ON b.approval_id = r.approval_id AND b.registered_check = 'source_fidelity'
JOIN reviewable_write_sources provenance ON provenance.source_id = r.source_id
    AND provenance.write_event_id = r.event_id
WHERE f.current AND provenance.extraction_position <= checked.through
  AND provenance.write_position <= checked.through
UNION ALL
SELECT f.revision, version.source_id, version.version_id, checked.through
FROM public_finding_revisions f
JOIN check_attempts checked ON checked.attempt_id = f.result ->> 'check_id'
JOIN check_registrations r ON r.registration_id = f.finding_id
JOIN check_bindings b ON b.approval_id = r.approval_id AND b.registered_check = 'state_transition'
JOIN LATERAL state_change_at(r.source_id, r.event_id, checked.through, r.basis_position) edge ON true
JOIN memory_version_content version ON version.position = edge.position
LEFT JOIN memory_version_content earlier ON earlier.position = edge.previous_position
WHERE f.current AND version.body IS NOT NULL AND edge.notice IS NOT NULL
  AND (edge.previous_position IS NULL OR earlier.body IS NOT NULL);

-- Wake the Workbench after asynchronous admission, independently of capture.
CREATE TRIGGER notify_finding_memory_use
AFTER INSERT OR DELETE ON finding_use_signals FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();

-- Share proof of use between the first-use signal and an exact task selection.
CREATE VIEW verified_finding_uses AS
SELECT
    review.finding_revision, link.context_position, link.retrieval_position, link.memory_index,
    link.recall_position AS recall_slot, version.position AS write_position
FROM verified_context_recalls link
JOIN journal_events context ON context.position = link.context_position
JOIN journal_sources execution ON execution.source_id = context.source_id
    AND execution.complete_context_mapping
JOIN memory_version_content version ON version.source_id = link.retrieval_source_id
    AND version.version_id = link.version_id
JOIN current_reviewed_memory_writes review ON review.source_id = version.source_id
    AND review.version_id = version.version_id
JOIN reviewable_model_requests request ON request.position = context.position
WHERE context.observation #>> '{payload,mapping_coverage}' = 'complete'
  AND jsonb_array_length(context.observation #> '{payload,memories}' -> link.memory_index::int
      -> 'sources') = 1
  AND context.observation #> '{payload,memories}' -> link.memory_index::int
      #>> '{injected,status}' = 'available'
  AND context.observation #> '{payload,memories}' -> link.memory_index::int
      #>> '{injected,text}' = version.body
  AND (
      SELECT count(*) FROM jsonb_array_elements(context.observation #> '{payload,memories}') fragment
      WHERE fragment #>> '{injected,text}' = version.body
  ) = 1
  AND unique_message_index(request.body, version.body) IS NOT NULL;

-- Register the first proof for each eligible review on this bounded page.
-- Event pages are provided by the asynchronous consumer, never by the Target.
CREATE FUNCTION register_finding_use_signals(bigint[], bigint, bigint, bigint)
RETURNS void LANGUAGE sql AS $$
INSERT INTO finding_use_signals (finding_revision, context_position, retrieval_position, memory_index, recall_slot)
SELECT DISTINCT ON (witness.finding_revision)
    witness.finding_revision, context_position, retrieval_position, memory_index, recall_slot
FROM verified_finding_uses witness
WHERE context_position = ANY($1)
  AND ($2::bigint IS NULL OR retrieval_position = $2)
  AND ($3::bigint IS NULL OR witness.finding_revision = $3)
  AND retrieval_position <= $4 AND write_position <= $4
  AND NOT EXISTS (
      SELECT 1 FROM finding_use_signals existing WHERE existing.finding_revision = witness.finding_revision
  )
ORDER BY witness.finding_revision, GREATEST(context_position, retrieval_position), context_position,
         memory_index, recall_slot
ON CONFLICT (finding_revision) DO NOTHING;
$$;

CREATE TABLE finding_investigations (
    finding_revision bigint PRIMARY KEY REFERENCES finding_revisions (revision) ON DELETE CASCADE,
    prepared_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    interrupted_at timestamptz,
    task_result_position bigint,
    task_context_position bigint,
    task_through bigint,
    CHECK (
        num_nonnulls(task_result_position, task_context_position, task_through) = 0 OR (
            num_nonnulls(task_result_position, task_context_position, task_through) = 3
            AND task_result_position <= task_through AND task_context_position <= task_through
        )
    )
);

CREATE TRIGGER notify_investigation
AFTER INSERT OR UPDATE ON finding_investigations FOR EACH ROW EXECUTE FUNCTION notify_finding_change();

CREATE FUNCTION prepare_confirmed_investigation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO finding_investigations (finding_revision)
    SELECT f.revision
    FROM public_finding_revisions f
    JOIN check_registrations r ON r.registration_id = f.finding_id
    JOIN check_bindings b ON b.approval_id = r.approval_id
    WHERE f.revision = NEW.revision AND f.current
      AND b.investigation_settings ->> 'trigger' = 'on_confirmed_violation'
    ON CONFLICT DO NOTHING;
    RETURN NULL;
END
$$;

CREATE TRIGGER prepare_confirmed_investigation
AFTER INSERT ON finding_revisions FOR EACH ROW EXECUTE FUNCTION prepare_confirmed_investigation();

-- Only a current, prepared public Finding may receive a tentative explanation.
-- References and fingerprints let reads recheck disclosure without copying evidence.
CREATE TABLE finding_proposals (
    finding_revision bigint REFERENCES finding_investigations ON DELETE CASCADE,
    round smallint CHECK (round BETWEEN 1 AND 3),
    proposal jsonb NOT NULL,
    evidence jsonb NOT NULL,
    proposed_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (finding_revision, round)
);

CREATE TRIGGER notify_finding_proposal
AFTER INSERT OR DELETE ON finding_proposals FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();
