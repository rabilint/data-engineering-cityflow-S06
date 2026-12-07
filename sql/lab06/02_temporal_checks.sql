-- Three temporal boundary checks with VALUES for customer S06-C000065 (updated_at = 2026-09-23T20:00:00Z)
WITH probe_points AS (
    SELECT * FROM (VALUES
        ('before_1us', '2026-09-23T20:00:00Z'::timestamptz - interval '1 microsecond'),
        ('exact_updated_at', '2026-09-23T20:00:00Z'::timestamptz),
        ('after_updated_at', '2026-09-23T20:00:00Z'::timestamptz + interval '1 day')
    ) AS v(point_name, ts)
)
SELECT p.point_name,
       p.ts,
       c.customer_key,
       c.customer_id,
       c.city,
       c.valid_from,
       c.valid_to,
       c.is_current
FROM probe_points p
JOIN dwh.dim_customer c
  ON c.customer_id = 'S06-C000065'
 AND p.ts >= c.valid_from
 AND p.ts < COALESCE(c.valid_to, 'infinity'::timestamptz)
ORDER BY p.ts;
