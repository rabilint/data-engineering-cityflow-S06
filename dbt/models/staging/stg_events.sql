SELECT
    event_id,
    delivery_id,
    order_id,
    event_type,
    occurred_at,
    available_at,
    courier_id,
    service_zone_id
FROM {{ source('accepted', 'delivery_events') }}
