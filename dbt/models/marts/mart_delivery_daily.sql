WITH delivery_with_orders AS (
    SELECT
        (o.created_at AT TIME ZONE 'Europe/Kyiv')::date AS report_date,
        o.merchant_key,
        o.currency,
        d.delivery_id,
        d.has_valid_duration,
        d.duration_minutes
    FROM {{ ref('int_delivery_times') }} d
    JOIN {{ ref('int_orders') }} o
      ON d.order_id = o.order_id
),
daily_agg AS (
    SELECT
        report_date,
        merchant_key,
        currency,
        COUNT(*)::bigint AS delivery_count,
        COUNT(*) FILTER (WHERE has_valid_duration)::bigint AS measured_count,
        COUNT(*) FILTER (WHERE NOT has_valid_duration)::bigint AS missing_duration_count,
        COALESCE(SUM(duration_minutes) FILTER (WHERE has_valid_duration), 0)::numeric(12, 2) AS total_duration_minutes,
        CASE
            WHEN COUNT(*) FILTER (WHERE has_valid_duration) = 0 THEN NULL
            ELSE ROUND(
                (SUM(duration_minutes) FILTER (WHERE has_valid_duration)
                 / COUNT(*) FILTER (WHERE has_valid_duration))::numeric,
                2
            )
        END AS avg_duration_minutes
    FROM delivery_with_orders
    GROUP BY report_date, merchant_key, currency
)
SELECT
    d.report_date,
    d.merchant_key,
    m.merchant_name,
    d.currency,
    d.delivery_count,
    d.measured_count,
    d.missing_duration_count,
    d.total_duration_minutes,
    d.avg_duration_minutes
FROM daily_agg d
JOIN {{ source('warehouse', 'dim_merchant') }} m
  ON d.merchant_key = m.merchant_key
