-- A change connects distinct records only when a current public Finding
-- resolves through the exact later creation that qualified the older write.
WITH anchor AS (
    SELECT version.position, write.event_id
    FROM memory_versions version
    JOIN journal_events write ON write.position = version.position
    WHERE version.source_id = $1 AND version.version_id = $2
), registrations AS (
    SELECT check_registration.registration_id
      FROM anchor JOIN check_registrations check_registration
        ON check_registration.source_id = $1 AND check_registration.event_id = anchor.event_id
     WHERE check_registration.basis_position IS NOT NULL
    UNION
    SELECT check_registration.registration_id
      FROM anchor JOIN check_registrations check_registration
        ON check_registration.basis_position = anchor.position
)
SELECT DISTINCT ON (replacement.position, earlier.position) jsonb_build_object(
           'version_id', earlier.observed_version_id,
           'captured_by', jsonb_build_object('source_id', earlier.source_id, 'event_id', earlier.event_id),
           'session_id', earlier.session_id,
           'received_at', to_char(earlier.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')
       ) AS earlier,
       jsonb_build_object(
           'version_id', replacement.observed_version_id,
           'captured_by', jsonb_build_object('source_id', replacement.source_id, 'event_id', replacement.event_id),
           'session_id', replacement.session_id,
           'received_at', to_char(replacement.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')
       ) AS replacement,
       jsonb_build_object('source_id', change.notice_source, 'event_id', change.notice_event) AS notice,
       jsonb_build_object('id', f.finding_id, 'revision', f.revision::text) AS finding
FROM registrations
JOIN check_registrations r USING (registration_id)
JOIN public_finding_revisions f ON f.finding_id = r.registration_id AND f.current
JOIN check_attempts a ON a.attempt_id = f.result ->> 'check_id' AND a.through <= $3
JOIN LATERAL reviewable_state_change_at(r.source_id, r.event_id, a.through, r.basis_position) change ON true
JOIN journal_events earlier ON earlier.source_id = r.source_id AND earlier.event_id = r.event_id
JOIN journal_events replacement ON replacement.position = r.basis_position
                             AND replacement.source_id = r.source_id
WHERE r.source_id = $1
ORDER BY replacement.position DESC, earlier.position DESC, f.revision DESC
LIMIT $4
