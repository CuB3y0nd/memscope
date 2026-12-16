-- The publisher releases only selected passages and trial observations.
-- Keep the source receipt private and reserve its identity after withdrawal.
CREATE TABLE memory_reviews (
    publication bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id uuid NOT NULL UNIQUE,
    source_digest text NOT NULL UNIQUE,
    evidence jsonb,
    behavior jsonb,
    published_by text NOT NULL DEFAULT current_user,
    published_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    compared_at timestamptz,
    compared_by text,
    withdrawn_at timestamptz,
    CHECK ((withdrawn_at IS NULL) = (evidence IS NOT NULL)),
    CHECK ((withdrawn_at IS NULL) = (behavior IS NOT NULL))
);

CREATE INDEX visible_memory_reviews ON memory_reviews (publication DESC)
WHERE withdrawn_at IS NULL;

CREATE TRIGGER notify_memory_review
AFTER INSERT OR UPDATE OR DELETE ON memory_reviews
FOR EACH ROW EXECUTE FUNCTION notify_finding_change();
