-- Immutable approved check revisions for the local Target.
CREATE TABLE check_bindings (
    approval_id text PRIMARY KEY,
    revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
    previous_approval_id text UNIQUE REFERENCES check_bindings (approval_id),
    source_id text NOT NULL REFERENCES journal_sources (source_id),
    subject_kind text NOT NULL CHECK (subject_kind IN ('task_result', 'retrieval', 'state_observed', 'context_use', 'mutation')),
    check_name text NOT NULL,
    registered_check text NOT NULL,
    registered_question jsonb NOT NULL,
    investigation_settings jsonb NOT NULL,
    registered_request_id uuid NOT NULL UNIQUE,
    registered_request_digest bytea NOT NULL CHECK (octet_length(registered_request_digest) = 32),
    definition_digest bytea NOT NULL CHECK (octet_length(definition_digest) = 32),
    approval_basis text NOT NULL,
    approved_by text NOT NULL,
    private boolean NOT NULL,
    attestation_allowed boolean NOT NULL,
    empty_reference_allowed boolean NOT NULL,
    fact_supply_verified boolean NOT NULL,
    approved_through bigint NOT NULL CHECK (approved_through >= 0),
    approved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- Manual checks have no cursor. Automatic ones start after approval.
    continuous_through bigint CHECK (continuous_through >= approved_through),
    revoked_at timestamptz,
    revoked_by text,
    revoked_through bigint CHECK (revoked_through >= approved_through),
    superseded_through bigint CHECK (superseded_through >= approved_through),
    CHECK ((revoked_at IS NULL) = (revoked_through IS NULL)),
    CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
    CHECK ((previous_approval_id IS NULL) = (revision = 1)),
    CHECK (superseded_through IS NULL OR revoked_at IS NULL),
    CHECK ((registered_check, subject_kind) IN (
        ('source_fidelity', 'mutation'), ('state_transition', 'mutation'), ('task_completion', 'task_result'),
        ('task_behavior', 'task_result'), ('effective_state', 'state_observed'),
        ('recall_coverage', 'retrieval'), ('context_coverage', 'context_use')
    )),
    CHECK (registered_check <> 'context_coverage' OR private),
    CHECK (fact_supply_verified = (registered_check IN ('recall_coverage', 'context_coverage'))),
    CHECK (registered_check NOT IN ('source_fidelity', 'task_completion', 'state_transition')
           OR NOT (attestation_allowed OR empty_reference_allowed)),
    UNIQUE (approval_id, source_id)
);
CREATE INDEX check_bindings_by_subject ON check_bindings (source_id, subject_kind)
    WHERE revoked_at IS NULL AND superseded_through IS NULL AND NOT private;

-- The local planned check requires one observed task start in its prepared session.
CREATE INDEX journal_task_starts_by_session
    ON journal_events (source_id, session_id, position)
    WHERE observation #>> '{payload,kind}' = 'task_started';

-- Independent data owns complete text and source material in Journal content.
CREATE TABLE check_input_data (
    approved_for_comparison boolean NOT NULL DEFAULT false,
    data_id text PRIMARY KEY,
    approval_id text NOT NULL REFERENCES check_bindings (approval_id),
    text_content bigint NOT NULL UNIQUE REFERENCES content_objects (content_id),
    source_content bigint UNIQUE REFERENCES content_objects (content_id),
    provenance jsonb NOT NULL,
    planned_slot text,
    task_input_digest bytea CHECK (octet_length(task_input_digest) = 32),
    planned_through bigint CHECK (planned_through >= 0),
    CHECK ((task_input_digest IS NULL) = (planned_through IS NULL)),
    CHECK (task_input_digest IS NULL OR planned_slot IS NOT NULL),
    original_data_id text REFERENCES check_input_data (data_id) ON DELETE CASCADE,
    approver text NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (data_id, approval_id)
);

-- Corrections append immutable binding revisions for the same observation.
CREATE TABLE check_inputs (
    input_id text NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    approval_id text NOT NULL,
    source_id text NOT NULL,
    event_id text NOT NULL,
    data_id text NOT NULL,
    confirmed_by text NOT NULL,
    confirmed_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    applicability jsonb NOT NULL,
    PRIMARY KEY (input_id, revision),
    UNIQUE (approval_id, source_id, event_id, revision),
    FOREIGN KEY (approval_id, source_id) REFERENCES check_bindings (approval_id, source_id),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id) ON DELETE CASCADE,
    FOREIGN KEY (data_id, approval_id) REFERENCES check_input_data (data_id, approval_id) ON DELETE CASCADE
);
CREATE INDEX check_inputs_by_data ON check_inputs (data_id);

CREATE TABLE check_registrations (
    registration_id text PRIMARY KEY,
    approval_id text NOT NULL,
    source_id text NOT NULL,
    event_id text NOT NULL,
    awaiting_extraction text,
    basis_position bigint REFERENCES journal_events (position) ON DELETE CASCADE,
    selected_by text NOT NULL,
    selected_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (approval_id, source_id) REFERENCES check_bindings (approval_id, source_id),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id) ON DELETE CASCADE,
    UNIQUE NULLS NOT DISTINCT (approval_id, source_id, event_id, basis_position)
);

-- A write can arrive before its exact extraction or before the final request
-- packet. Keep the unresolved source key on that registration. Each commit
-- queues a key only, leaving all fan-out and qualification to the worker.
CREATE INDEX checks_waiting_for_extraction
    ON check_registrations (source_id, awaiting_extraction, registration_id)
    WHERE awaiting_extraction IS NOT NULL;

CREATE TABLE check_source_changes (
    change_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id text NOT NULL,
    event_id text NOT NULL
);

CREATE FUNCTION queue_inline_extraction() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO check_source_changes (source_id, event_id) VALUES (NEW.source_id, NEW.event_id);
    RETURN NULL;
END
$$;

CREATE TRIGGER queue_complete_extraction
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,name}' = 'extract'
      AND NEW.observation #>> '{payload,status}' = 'returned'
      AND NEW.observation #>> '{payload,inputs,request,status}' = 'available')
EXECUTE FUNCTION queue_inline_extraction();

-- A backend update and its authenticated task entry can commit separately.
-- Wake the worker only for an execution source's registered change principal.
CREATE FUNCTION queue_trusted_change_notice() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO check_source_changes (source_id, event_id)
    SELECT source_id, event_id FROM trusted_change_notices WHERE position = NEW.position;
    RETURN NULL;
END
$$;

CREATE TRIGGER queue_change_notice
AFTER INSERT ON journal_events FOR EACH ROW
WHEN (NEW.observation #>> '{payload,kind}' = 'task_started'
      AND NEW.observation ? 'authentication')
EXECUTE FUNCTION queue_trusted_change_notice();

CREATE FUNCTION queue_attached_extraction() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO check_source_changes (source_id, event_id)
    SELECT owner.source_id, owner.event_id FROM content_refs owner
    JOIN journal_events event USING (source_id, event_id)
    WHERE owner.content_id = NEW.content_id AND owner.field = 'model_request'
      AND event.observation #>> '{payload,name}' = 'extract'
      AND event.observation #>> '{payload,status}' = 'returned';
    RETURN NULL;
END
$$;

CREATE TRIGGER queue_verified_extraction
AFTER UPDATE OF verified ON content_objects FOR EACH ROW
WHEN (NEW.verified AND NOT OLD.verified AND NEW.source_complete)
EXECUTE FUNCTION queue_attached_extraction();

-- The same frozen attempt owns pending work and its original result.
CREATE TABLE check_attempts (
    attempt_id text PRIMARY KEY,
    registration_id text NOT NULL REFERENCES check_registrations (registration_id) ON DELETE CASCADE,
    input_id text,
    input_revision bigint,
    through bigint NOT NULL CHECK (through >= 0),
    recall_complete boolean NOT NULL,
    evidence_digest bytea CHECK (octet_length(evidence_digest) = 32),
    job_id text UNIQUE,
    request_digest bytea CHECK (octet_length(request_digest) = 32),
    result jsonb,
    proof jsonb,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((input_id IS NULL) = (input_revision IS NULL)),
    CHECK ((request_digest IS NULL) = (job_id IS NULL)),
    CHECK (job_id IS NOT NULL OR result IS NOT NULL),
    FOREIGN KEY (input_id, input_revision) REFERENCES check_inputs (input_id, revision) ON DELETE CASCADE,
    UNIQUE NULLS NOT DISTINCT (registration_id, input_id, input_revision, evidence_digest)
);

-- Wake authorized Workbench readers on commit, including checks that pass.
-- The channel carries no check identities, and private work never signals it.
CREATE FUNCTION notify_public_check_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM check_registrations r JOIN check_bindings b USING (approval_id)
        WHERE r.registration_id = NEW.registration_id AND NOT b.private
    ) THEN
        PERFORM pg_notify('memscope_workbench_changed', '');
    END IF;
    RETURN NULL;
END
$$;

CREATE TRIGGER notify_public_check_attempt
AFTER INSERT OR UPDATE OF result ON check_attempts FOR EACH ROW
EXECUTE FUNCTION notify_public_check_change();

-- Retry records store a normalized fingerprint and a durable reference.
CREATE TABLE check_submissions (
    actor text NOT NULL,
    request_id uuid NOT NULL,
    fingerprint bytea NOT NULL CHECK (octet_length(fingerprint) = 32),
    attempt_id text NOT NULL REFERENCES check_attempts (attempt_id) ON DELETE CASCADE,
    PRIMARY KEY (actor, request_id)
);

CREATE TABLE reference_submissions (
    actor text NOT NULL,
    request_id uuid NOT NULL,
    fingerprint bytea NOT NULL CHECK (octet_length(fingerprint) = 32),
    data_id text NOT NULL REFERENCES check_input_data (data_id) ON DELETE CASCADE,
    input jsonb,
    PRIMARY KEY (actor, request_id)
);

-- Erasing an independent owner releases its owned material.
CREATE FUNCTION release_check_input_content() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM content_chunks WHERE content_id IN (OLD.text_content, OLD.source_content);
    DELETE FROM content_objects WHERE content_id IN (OLD.text_content, OLD.source_content);
    RETURN OLD;
END
$$;

CREATE TRIGGER release_check_input_content_after_delete
AFTER DELETE ON check_input_data FOR EACH ROW EXECUTE FUNCTION release_check_input_content();

CREATE INDEX continuous_checks_by_position ON check_bindings (continuous_through, approval_id)
    WHERE revoked_at IS NULL AND continuous_through IS NOT NULL;
CREATE INDEX journal_events_by_check_subject
    ON journal_events (source_id, (observation #>> '{payload,kind}'), position);
