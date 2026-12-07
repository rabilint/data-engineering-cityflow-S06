SELECT *
FROM {{ ref('mart_delivery_daily') }}
WHERE measured_count + missing_duration_count <> delivery_count
