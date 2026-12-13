-- Data approved by the Journal owner stays outside public check projections.
CREATE TABLE rule_input_data (
    input_id text PRIMARY KEY,
    rule_id text NOT NULL REFERENCES rule_bindings (rule_id),
    input jsonb NOT NULL,
    fingerprint bytea NOT NULL CHECK (octet_length(fingerprint) = 32),
    approved_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (input_id, rule_id),
    UNIQUE (rule_id, fingerprint)
);

-- Selection pins the input and one actual result at an explicit Journal cut.
CREATE TABLE selected_retrievals (
    check_id text PRIMARY KEY,
    rule_id text NOT NULL,
    source_id text NOT NULL,
    event_id text NOT NULL,
    input_id text,
    through bigint NOT NULL CHECK (through >= 0),
    applicability_basis text,
    coverage_basis text,
    request_sha256 text CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
    CHECK ((input_id IS NULL) = (applicability_basis IS NULL)),
    FOREIGN KEY (rule_id, source_id) REFERENCES rule_bindings (rule_id, source_id),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id) ON DELETE CASCADE,
    FOREIGN KEY (input_id, rule_id) REFERENCES rule_input_data (input_id, rule_id) ON DELETE CASCADE,
    UNIQUE (rule_id, source_id, event_id)
);

CREATE INDEX selected_retrievals_by_event ON selected_retrievals (source_id, event_id);
CREATE INDEX selected_retrievals_by_input ON selected_retrievals (input_id);

-- Use the same immutable results store. Removing a private prerequisite also
-- removes its dependent result. Execution Hook public reads never see it.
ALTER TABLE selected_checks
    ADD COLUMN private_selection text UNIQUE REFERENCES selected_retrievals (check_id) ON DELETE CASCADE,
    ADD CHECK (private_selection IS NULL OR private_selection = check_id);
