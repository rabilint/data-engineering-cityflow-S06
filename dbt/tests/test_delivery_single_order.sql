SELECT delivery_id
FROM {{ ref('stg_events') }}
GROUP BY delivery_id
HAVING COUNT(DISTINCT order_id) > 1
