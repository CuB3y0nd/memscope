-- A global allocation sequence prevents a retired reference from being reused
-- after evidence erasure. A Finding identity comes from its logical registration.
CREATE TABLE finding_revisions (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    finding_id text NOT NULL REFERENCES check_registrations (registration_id) ON DELETE CASCADE,
    check_id text NOT NULL UNIQUE REFERENCES check_attempts (attempt_id) ON DELETE CASCADE
);

CREATE VIEW public_finding_revisions AS
SELECT f.finding_id, f.revision, a.result,
       b.revoked_at IS NULL AND a.input_revision IS NOT DISTINCT FROM (
           SELECT i.revision FROM rule_inputs i
           WHERE i.rule_id = r.rule_id AND i.source_id = r.source_id
             AND i.event_id = r.event_id
           ORDER BY i.revision DESC LIMIT 1
       ) AS current
FROM finding_revisions f JOIN check_attempts a ON a.attempt_id = f.check_id
JOIN check_registrations r USING (registration_id)
JOIN rule_bindings b USING (rule_id)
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

CREATE TRIGGER notify_finding_rule_revocation
AFTER UPDATE OF revoked_at ON rule_bindings FOR EACH ROW
WHEN (NOT NEW.private AND OLD.revoked_at IS DISTINCT FROM NEW.revoked_at)
EXECUTE FUNCTION notify_finding_change();

CREATE FUNCTION notify_finding_input_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM check_registrations r JOIN check_attempts a USING (registration_id)
        JOIN finding_revisions f ON f.check_id = a.attempt_id
        WHERE (r.rule_id, r.source_id, r.event_id) = (
            COALESCE(NEW.rule_id, OLD.rule_id),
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
AFTER INSERT OR DELETE ON rule_inputs FOR EACH ROW
EXECUTE FUNCTION notify_finding_input_change();
