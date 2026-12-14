-- Selected bindings have no cursor. Continuous advances only with committed checks.
ALTER TABLE rule_bindings ADD COLUMN continuous_through bigint
    CHECK (continuous_through >= approved_through);
CREATE INDEX continuous_checks_by_position ON rule_bindings (continuous_through, rule_id)
    WHERE revoked_at IS NULL AND continuous_through IS NOT NULL;
CREATE INDEX journal_events_by_check_subject
    ON journal_events (source_id, (observation #>> '{payload,kind}'), position);
