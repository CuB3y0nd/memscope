-- Index retained text for literal Unicode caseless search in the Journal.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX memory_body_by_search_text
    ON content_objects USING gin ((casefold(memory_body COLLATE pg_catalog.pg_unicode_fast)) gin_trgm_ops)
    WHERE memory_body IS NOT NULL;
