CREATE TABLE current_fact_specifications (
    id text NOT NULL,
    version bigint NOT NULL CHECK (version BETWEEN 1 AND 4294967295),
    rule_id text NOT NULL,
    source_id text NOT NULL REFERENCES journal_sources (source_id),
    definition jsonb NOT NULL CHECK (jsonb_typeof(definition) = 'object'),
    PRIMARY KEY (id, version, rule_id)
);

CREATE TABLE check_results (
    id text PRIMARY KEY,
    source_id text NOT NULL,
    event_id text NOT NULL,
    specification_id text NOT NULL,
    specification_version bigint NOT NULL,
    rule_id text NOT NULL,
    record jsonb NOT NULL CHECK (jsonb_typeof(record) = 'object'),
    FOREIGN KEY (source_id, event_id) REFERENCES journal_events (source_id, event_id),
    FOREIGN KEY (specification_id, specification_version, rule_id)
        REFERENCES current_fact_specifications (id, version, rule_id)
);
