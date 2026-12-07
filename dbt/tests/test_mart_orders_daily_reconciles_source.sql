WITH src AS (
    SELECT
        (created_at AT TIME ZONE 'Europe/Kyiv')::date AS report_date,
        merchant_key,
        currency,
        COUNT(*)::bigint AS order_count,
        SUM(total_amount)::numeric(14, 2) AS order_amount
    FROM {{ source('order_source', 'fact_orders') }}
    WHERE order_status = 'delivered'
    GROUP BY 1, 2, 3
),
mart AS (
    SELECT report_date, merchant_key, currency, order_count, order_amount
    FROM {{ ref('mart_orders_daily') }}
)
(SELECT * FROM src EXCEPT ALL SELECT * FROM mart)
UNION ALL
(SELECT * FROM mart EXCEPT ALL SELECT * FROM src)
