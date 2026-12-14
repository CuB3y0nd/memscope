-- Sharing a rule does not share an independently supplied reference.
ALTER TABLE rule_input_data ADD COLUMN approved_for_comparison boolean NOT NULL DEFAULT false;

-- Retain a scoped, sanitized result in the Finding's own Journal. Never
-- resolve an isolated arm's evidence under this Journal's read authority.
CREATE TABLE finding_experiments (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    experiment_id uuid NOT NULL UNIQUE,
    finding_revision bigint NOT NULL REFERENCES finding_revisions (revision) ON DELETE CASCADE,
    report jsonb NOT NULL,
    approved_by text NOT NULL,
    withdrawn_at timestamptz
);
CREATE INDEX finding_experiments_by_finding
    ON finding_experiments (finding_revision, revision DESC) WHERE withdrawn_at IS NULL;

CREATE TRIGGER notify_finding_experiment
AFTER INSERT OR UPDATE OR DELETE ON finding_experiments FOR EACH ROW
EXECUTE FUNCTION notify_finding_change();
