SELECT report_date, merchant_key, currency
FROM {{ ref('mart_delivery_daily') }}
GROUP BY report_date, merchant_key, currency
HAVING COUNT(*) > 1
