WITH delivered_orders AS (
    SELECT
        o.order_id,
        (o.created_at AT TIME ZONE 'Europe/Kyiv')::date AS report_date,
        o.merchant_key,
        o.currency,
        o.total_amount,
        COALESCE(i.known_units, 0) AS known_units,
        CASE WHEN i.order_id IS NULL THEN 1 ELSE 0 END AS is_without_items
    FROM {{ ref('int_orders') }} o
    LEFT JOIN {{ ref('int_items_by_order') }} i
      ON o.order_id = i.order_id
    WHERE o.order_status = 'delivered'
),
daily_agg AS (
    SELECT
        report_date,
        merchant_key,
        currency,
        COUNT(*)::bigint AS order_count,
        SUM(total_amount)::numeric(14, 2) AS order_amount,
        ROUND(SUM(total_amount) / COUNT(*), 2) AS avg_order_amount,
        SUM(known_units)::bigint AS known_units,
        SUM(is_without_items)::bigint AS orders_without_items
    FROM delivered_orders
    GROUP BY report_date, merchant_key, currency
)
SELECT
    d.report_date,
    d.merchant_key,
    m.merchant_name,
    d.currency,
    d.order_count,
    d.order_amount,
    d.avg_order_amount,
    d.known_units,
    d.orders_without_items
FROM daily_agg d
JOIN {{ source('warehouse', 'dim_merchant') }} m
  ON d.merchant_key = m.merchant_key
