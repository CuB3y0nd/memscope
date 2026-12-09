-- Index retained text for literal Unicode caseless search in the Journal.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX memory_versions_by_search_text
    ON memory_versions USING gin ((casefold(body COLLATE pg_catalog.pg_unicode_fast)) gin_trgm_ops);
