, turns AS MATERIALIZED (
    SELECT timezone($1, timing.at)::date AS date,
           w.purpose = 'investigation' AS analyst,
           w.final, w.estimate, w.charged_credits, w.elapsed_ms,
           w.input_tokens, w.cached_input_tokens, w.output_tokens,
           CASE WHEN w.final THEN
               ((w.input_tokens - w.cached_input_tokens) * price.input_rate
                   + w.cached_input_tokens * price.cache_rate
                   + w.output_tokens * price.output_rate) / 1000000::numeric
           END AS reference_usd
    FROM bounds
    JOIN work_receipts r ON r.provider = 'codex'
    CROSS JOIN LATERAL (SELECT coalesce(r.dispatched_at, r.updated_at) AS at) timing
    JOIN measured_work w USING (attempt_id)
    LEFT JOIN usd_reference price ON price.model = w.model
        AND r.receipt ->> 'speed' = 'standard'
    WHERE timing.at >= timezone($1, first_day::timestamp)
      AND timing.at < timezone($1, end_day::timestamp)
), daily AS (
    SELECT date, count(*) AS attempts,
           count(*) FILTER (WHERE NOT final OR estimate IS NULL) AS unpriced,
           count(*) FILTER (WHERE reference_usd IS NULL) AS unpriced_usd,
           sum(estimate) FILTER (WHERE analyst AND final) AS analyst,
           sum(estimate) FILTER (WHERE NOT analyst AND final) AS review,
           coalesce(sum(reference_usd) FILTER (WHERE analyst),
               CASE WHEN count(*) FILTER (WHERE analyst) = 0 THEN 0 END) AS analyst_usd,
           coalesce(sum(reference_usd) FILTER (WHERE NOT analyst),
               CASE WHEN count(*) FILTER (WHERE NOT analyst) = 0 THEN 0 END) AS review_usd
    FROM turns GROUP BY date
), by_role AS (
    SELECT roles.analyst, jsonb_build_object(
        'attempts', count(t.date)::text,
        'unpriced_attempts', count(t.date) FILTER (WHERE NOT final OR estimate IS NULL)::text,
        'unconfirmed_charges', count(t.date) FILTER (WHERE NOT final OR charged_credits IS NULL)::text,
        'incomplete_tokens', count(t.date) FILTER (WHERE NOT final OR input_tokens IS NULL
            OR cached_input_tokens IS NULL OR output_tokens IS NULL)::text,
        'input_tokens', coalesce(sum(input_tokens) FILTER (WHERE final), 0)::text,
        'cached_input_tokens', coalesce(sum(cached_input_tokens) FILTER (WHERE final), 0)::text,
        'output_tokens', coalesce(sum(output_tokens) FILTER (WHERE final), 0)::text,
        'timed_attempts', count(t.date) FILTER (WHERE final AND elapsed_ms > 0)::text,
        'median_elapsed_ms', percentile_disc(0.5) WITHIN GROUP (ORDER BY elapsed_ms)
            FILTER (WHERE final AND elapsed_ms > 0)::text
    ) AS summary
    FROM (VALUES (true), (false)) roles(analyst)
    LEFT JOIN turns t ON roles.analyst = t.analyst
    GROUP BY roles.analyst
)
SELECT jsonb_build_object(
    'days', (
        SELECT jsonb_agg(jsonb_build_object(
            'date', to_char(first_day + n, 'YYYY-MM-DD'),
            'analyst_credits', trim_scale(coalesce(d.analyst, 0))::text,
            'review_credits', trim_scale(coalesce(d.review, 0))::text,
            'analyst_usd', trim_scale(CASE WHEN d.date IS NULL THEN 0 ELSE d.analyst_usd END)::text,
            'review_usd', trim_scale(CASE WHEN d.date IS NULL THEN 0 ELSE d.review_usd END)::text,
            'attempts', coalesce(d.attempts, 0)::text,
            'unpriced_attempts', coalesce(d.unpriced, 0)::text,
            'unpriced_usd_attempts', coalesce(d.unpriced_usd, 0)::text
        ) ORDER BY n)
        FROM bounds CROSS JOIN generate_series(0, $2::int - 1) n
        LEFT JOIN daily d ON d.date = first_day + n
    ),
    'analyst', (SELECT summary FROM by_role WHERE analyst),
    'review', (SELECT summary FROM by_role WHERE NOT analyst),
    'estimated_credits', trim_scale(coalesce(sum(estimate) FILTER (WHERE final), 0))::text,
    'reference_usd', trim_scale(sum(reference_usd))::text,
    'unpriced_usd_attempts', count(*) FILTER (WHERE reference_usd IS NULL)::text,
    'charged_credits', trim_scale(coalesce(sum(charged_credits) FILTER (WHERE final), 0))::text
)
FROM turns
