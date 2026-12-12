-- The preview Journal belongs to one Target. Each approval restricts the
-- compiled declaration to its registered Execution Hook.
CREATE TABLE rule_bindings (
    rule_id text PRIMARY KEY,
    source_id text NOT NULL REFERENCES journal_sources (source_id),
    rule_name text NOT NULL,
    rule_source text NOT NULL,
    source_digest bytea NOT NULL CHECK (octet_length(source_digest) = 32),
    compiler_environment jsonb NOT NULL,
    approval_basis text NOT NULL,
    approved_through bigint NOT NULL CHECK (approved_through >= 0),
    approved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at timestamptz,
    revoked_through bigint CHECK (revoked_through >= approved_through),
    CHECK ((revoked_at IS NULL) = (revoked_through IS NULL)),
    UNIQUE (rule_id, source_id)
);

-- One logical check per approved rule revision and actual event. If its
-- supporting event is erased, the result cannot expose derived evidence.
CREATE TABLE selected_checks (
    check_id text PRIMARY KEY,
    rule_id text NOT NULL,
    source_id text NOT NULL,
    event_id text NOT NULL,
    result jsonb NOT NULL,
    FOREIGN KEY (rule_id, source_id) REFERENCES rule_bindings (rule_id, source_id),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id) ON DELETE CASCADE,
    UNIQUE (rule_id, source_id, event_id)
);

CREATE INDEX selected_checks_by_subject ON selected_checks (source_id, event_id);
