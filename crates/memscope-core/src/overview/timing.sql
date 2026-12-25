SELECT jsonb_build_object(
    'finding', jsonb_build_object('id', f.finding_id, 'revision', f.revision::text),
    'summary', a.proof #>> '{verification,publication,reason}',
    'subject_kind', 'mutation',
    'evidence', jsonb_build_object(
        'context', jsonb_build_object('source_id', context.source_id, 'event_id', context.event_id),
        'through', greatest(review.through, context.position, signal.retrieval_position)::text
    ),
    'seconds', trunc(extract(epoch FROM context.received_at -
        (a.result ->> 'checked_at')::timestamptz))::text
)
FROM bounds
JOIN journal_events context ON context.received_at >= timezone($1, first_day::timestamp)
    AND context.received_at < timezone($1, end_day::timestamp)
JOIN finding_use_signals signal ON signal.context_position = context.position
JOIN current_reviewed_memory_writes review ON review.finding_revision = signal.finding_revision
JOIN reviewable_model_requests request ON request.position = context.position
JOIN finding_revisions f ON f.revision = signal.finding_revision
JOIN check_attempts a ON a.attempt_id = f.check_id
ORDER BY context.received_at DESC, f.revision DESC LIMIT 5
