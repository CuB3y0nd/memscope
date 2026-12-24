WITH clock AS (
    SELECT timezone($1::text, transaction_timestamp())::date AS today
), bounds AS (
    SELECT COALESCE($3::text::date, today - ($2::int - 1)) AS first_day,
           COALESCE($3::text::date, today) + 1 AS end_day
    FROM clock
    WHERE $3::text IS NULL OR $3::text::date BETWEEN today - 29 AND today
)
