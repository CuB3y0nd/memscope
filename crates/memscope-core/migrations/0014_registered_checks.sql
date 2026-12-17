-- Registered definitions have no compiler state or editable source.
ALTER TABLE rule_bindings RENAME COLUMN source_digest TO definition_digest;

ALTER TABLE rule_bindings
    ADD COLUMN registered_check text CHECK (registered_check = 'source_fidelity'),
    ADD COLUMN registered_question jsonb,
    ADD COLUMN registered_request_id uuid UNIQUE,
    ADD COLUMN registered_request_digest bytea CHECK (octet_length(registered_request_digest) = 32),
    ALTER COLUMN rule_source DROP NOT NULL,
    ALTER COLUMN compiler_environment DROP NOT NULL,
    ADD CONSTRAINT rule_binding_definition CHECK (
        (registered_check IS NULL AND subject_kind <> 'mutation' AND rule_source IS NOT NULL AND compiler_environment IS NOT NULL
         AND registered_question IS NULL AND registered_request_id IS NULL AND registered_request_digest IS NULL)
        OR
        (registered_check IS NOT NULL AND rule_source IS NULL AND compiler_environment IS NULL
         AND registered_question IS NOT NULL AND registered_request_id IS NOT NULL
         AND registered_request_digest IS NOT NULL AND subject_kind = 'mutation' AND parameter IS NULL)
    );

-- A late or removed source can change the available evidence for one write.
ALTER TABLE check_attempts
    DROP CONSTRAINT check_attempts_registration_id_input_id_input_revision_key,
    ADD COLUMN evidence_digest bytea CHECK (octet_length(evidence_digest) = 32),
    ADD UNIQUE NULLS NOT DISTINCT (registration_id, input_id, input_revision, evidence_digest);

CREATE OR REPLACE VIEW public_finding_revisions AS
SELECT f.finding_id, f.revision, a.result,
       b.revoked_at IS NULL AND a.input_revision IS NOT DISTINCT FROM (
           SELECT i.revision FROM rule_inputs i
           WHERE i.rule_id = r.rule_id AND i.source_id = r.source_id
             AND i.event_id = r.event_id
           ORDER BY i.revision DESC LIMIT 1
       ) AND (b.registered_check IS NULL OR (b.superseded_through IS NULL AND a.attempt_id = (
           SELECT latest.attempt_id FROM check_attempts latest
           WHERE latest.registration_id = a.registration_id
           ORDER BY latest.created_at DESC, latest.attempt_id DESC LIMIT 1
       ))) AS current
FROM finding_revisions f JOIN check_attempts a ON a.attempt_id = f.check_id
JOIN check_registrations r USING (registration_id)
JOIN rule_bindings b USING (rule_id)
WHERE NOT b.private;
