, public_results AS (
    SELECT a.attempt_id AS id, b.subject_kind, r.source_id, r.event_id, a.result ->> 'check_name' AS name,
           a.result ->> 'checked_at' AS checked_at, a.result ->> 'outcome' AS outcome
    FROM bounds
    JOIN check_attempts a ON
        (a.result ->> 'checked_at') COLLATE "C" >= to_char(
            timezone($1, first_day::timestamp) AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS')
        AND (a.result ->> 'checked_at') COLLATE "C" < to_char(
            timezone($1, end_day::timestamp) AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS')
    JOIN check_registrations r USING (registration_id)
    JOIN check_bindings b USING (approval_id)
    WHERE NOT b.private AND a.result ->> 'outcome' IN ('satisfied', 'violated', 'inconclusive')
)
