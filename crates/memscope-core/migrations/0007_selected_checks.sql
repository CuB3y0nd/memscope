-- Immutable approved rule revisions for the local Target.
CREATE TABLE rule_bindings (
    rule_id text PRIMARY KEY,
    revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
    previous_rule_id text UNIQUE REFERENCES rule_bindings (rule_id),
    source_id text NOT NULL REFERENCES journal_sources (source_id),
    subject_kind text NOT NULL CHECK (subject_kind IN ('task_result', 'retrieval', 'state_observed', 'context_use', 'mutation')),
    parameter text,
    rule_name text NOT NULL,
    rule_source text NOT NULL,
    source_digest bytea NOT NULL CHECK (octet_length(source_digest) = 32),
    compiler_environment jsonb NOT NULL,
    approval_basis text NOT NULL,
    approved_by text NOT NULL,
    private boolean NOT NULL,
    attestation_allowed boolean NOT NULL,
    empty_reference_allowed boolean NOT NULL,
    fact_supply_verified boolean NOT NULL,
    approved_through bigint NOT NULL CHECK (approved_through >= 0),
    approved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at timestamptz,
    revoked_by text,
    revoked_through bigint CHECK (revoked_through >= approved_through),
    superseded_through bigint CHECK (superseded_through >= approved_through),
    CHECK ((revoked_at IS NULL) = (revoked_through IS NULL)),
    CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
    CHECK ((previous_rule_id IS NULL) = (revision = 1)),
    CHECK (superseded_through IS NULL OR revoked_at IS NULL),
    UNIQUE (rule_id, source_id)
);
CREATE INDEX rule_bindings_by_subject ON rule_bindings (source_id, subject_kind)
    WHERE revoked_at IS NULL AND superseded_through IS NULL AND NOT private;

-- Editing appends immutable revisions. An approval consumes one exact proposal.
CREATE TABLE rule_drafts (
    draft_id uuid NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    title text NOT NULL,
    editor text NOT NULL,
    source text NOT NULL,
    source_digest text NOT NULL CHECK (length(source_digest) = 64),
    compiler_environment jsonb NOT NULL,
    replaces_rule_id text REFERENCES rule_bindings (rule_id),
    binding jsonb,
    binding_digest text CHECK (length(binding_digest) = 64),
    approval_id text UNIQUE REFERENCES rule_bindings (rule_id),
    discarded boolean NOT NULL DEFAULT false,
    request_id uuid NOT NULL UNIQUE,
    request_digest bytea NOT NULL CHECK (octet_length(request_digest) = 32),
    saved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((binding IS NULL) = (binding_digest IS NULL)),
    CHECK (approval_id IS NULL OR binding IS NOT NULL),
    CHECK (NOT discarded OR approval_id IS NULL),
    PRIMARY KEY (draft_id, revision)
);

-- The local planned check requires one observed task start in its prepared session.
CREATE INDEX journal_task_starts_by_session
    ON journal_events (source_id, session_id, position)
    WHERE observation #>> '{payload,kind}' = 'task_started';

-- Independent data owns complete text and source material in Journal content.
CREATE TABLE rule_input_data (
    data_id text PRIMARY KEY,
    rule_id text NOT NULL REFERENCES rule_bindings (rule_id),
    text_content bigint NOT NULL UNIQUE REFERENCES content_objects (content_id),
    source_content bigint UNIQUE REFERENCES content_objects (content_id),
    provenance jsonb NOT NULL,
    planned_slot text,
    task_input_digest bytea CHECK (octet_length(task_input_digest) = 32),
    planned_through bigint CHECK (planned_through >= 0),
    CHECK ((task_input_digest IS NULL) = (planned_through IS NULL)),
    CHECK (task_input_digest IS NULL OR planned_slot IS NOT NULL),
    original_data_id text REFERENCES rule_input_data (data_id) ON DELETE CASCADE,
    approver text NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (data_id, rule_id)
);

-- Corrections append immutable binding revisions for the same observation.
CREATE TABLE rule_inputs (
    input_id text NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    rule_id text NOT NULL,
    source_id text NOT NULL,
    event_id text NOT NULL,
    data_id text NOT NULL,
    confirmed_by text NOT NULL,
    confirmed_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    applicability jsonb NOT NULL,
    PRIMARY KEY (input_id, revision),
    UNIQUE (rule_id, source_id, event_id, revision),
    FOREIGN KEY (rule_id, source_id) REFERENCES rule_bindings (rule_id, source_id),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id) ON DELETE CASCADE,
    FOREIGN KEY (data_id, rule_id) REFERENCES rule_input_data (data_id, rule_id) ON DELETE CASCADE
);
CREATE INDEX rule_inputs_by_data ON rule_inputs (data_id);

CREATE TABLE check_registrations (
    registration_id text PRIMARY KEY,
    rule_id text NOT NULL,
    source_id text NOT NULL,
    event_id text NOT NULL,
    selected_by text NOT NULL,
    selected_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rule_id, source_id) REFERENCES rule_bindings (rule_id, source_id),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id) ON DELETE CASCADE,
    UNIQUE (rule_id, source_id, event_id)
);

-- The same frozen attempt owns pending work and its original result.
CREATE TABLE check_attempts (
    attempt_id text PRIMARY KEY,
    registration_id text NOT NULL REFERENCES check_registrations (registration_id) ON DELETE CASCADE,
    input_id text,
    input_revision bigint,
    through bigint NOT NULL CHECK (through >= 0),
    recall_complete boolean NOT NULL,
    job_id text UNIQUE,
    request_digest bytea CHECK (octet_length(request_digest) = 32),
    result jsonb,
    proof jsonb,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((input_id IS NULL) = (input_revision IS NULL)),
    CHECK ((request_digest IS NULL) = (job_id IS NULL)),
    CHECK (job_id IS NOT NULL OR result IS NOT NULL),
    FOREIGN KEY (input_id, input_revision) REFERENCES rule_inputs (input_id, revision) ON DELETE CASCADE,
    UNIQUE NULLS NOT DISTINCT (registration_id, input_id, input_revision)
);

-- Wake authorized Workbench readers on commit, including checks that pass.
-- The channel carries no check identities, and private work never signals it.
CREATE FUNCTION notify_public_check_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM check_registrations r JOIN rule_bindings b USING (rule_id)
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
    data_id text NOT NULL REFERENCES rule_input_data (data_id) ON DELETE CASCADE,
    input jsonb,
    PRIMARY KEY (actor, request_id)
);

-- Erasing an independent owner releases its owned material.
CREATE FUNCTION release_rule_input_content() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM content_chunks WHERE content_id IN (OLD.text_content, OLD.source_content);
    DELETE FROM content_objects WHERE content_id IN (OLD.text_content, OLD.source_content);
    RETURN OLD;
END
$$;

CREATE TRIGGER release_rule_input_content_after_delete
AFTER DELETE ON rule_input_data FOR EACH ROW EXECUTE FUNCTION release_rule_input_content();
