-- One investigation identity for each admitted rule and subject. Revisions
-- reference the immutable independent result that supports them.
CREATE TABLE finding_revisions (
    finding_id text NOT NULL REFERENCES check_registrations (registration_id) ON DELETE CASCADE,
    revision bigint NOT NULL CHECK (revision > 0),
    check_id text NOT NULL UNIQUE REFERENCES check_attempts (attempt_id) ON DELETE CASCADE,
    position bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    PRIMARY KEY (finding_id, revision)
);
