, totals AS (
    SELECT timezone($1, checked_at::timestamptz)::date AS date,
        count(*) FILTER (WHERE outcome = 'satisfied') AS satisfied,
        count(*) FILTER (WHERE outcome = 'violated') AS violated,
        count(*) FILTER (WHERE outcome = 'inconclusive') AS inconclusive
    FROM public_results GROUP BY 1
)
SELECT jsonb_build_object('date', to_char(first_day + n, 'YYYY-MM-DD'),
     'satisfied', COALESCE(t.satisfied, 0)::text,
     'violated', COALESCE(t.violated, 0)::text,
     'inconclusive', COALESCE(t.inconclusive, 0)::text)
FROM bounds CROSS JOIN generate_series(0, $2::int - 1) n
LEFT JOIN totals t ON t.date = first_day + n ORDER BY n
