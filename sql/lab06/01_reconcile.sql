-- 1. Row count reconciliation: validated vs dwh
SELECT 'orders' AS entity,
       (SELECT COUNT(*) FROM validated.orders) AS source_cnt,
       (SELECT COUNT(*) FROM dwh.fact_orders) AS dwh_cnt,
       (SELECT COUNT(*) FROM dwh.fact_orders) - (SELECT COUNT(*) FROM validated.orders) AS diff
UNION ALL
SELECT 'order_items' AS entity,
       (SELECT COUNT(*) FROM validated.order_items) AS source_cnt,
       (SELECT COUNT(*) FROM dwh.fact_order_items) AS dwh_cnt,
       (SELECT COUNT(*) FROM dwh.fact_order_items) - (SELECT COUNT(*) FROM validated.order_items) AS diff;

-- 2. Key parity in both directions (EXCEPT ALL)
SELECT 'orders_source_minus_dwh' AS check_name, COUNT(*) AS diff_rows FROM (
    SELECT order_id FROM validated.orders
    EXCEPT ALL
    SELECT order_id FROM dwh.fact_orders
) t
UNION ALL
SELECT 'orders_dwh_minus_source' AS check_name, COUNT(*) AS diff_rows FROM (
    SELECT order_id FROM dwh.fact_orders
    EXCEPT ALL
    SELECT order_id FROM validated.orders
) t
UNION ALL
SELECT 'items_source_minus_dwh' AS check_name, COUNT(*) AS diff_rows FROM (
    SELECT order_item_id FROM validated.order_items
    EXCEPT ALL
    SELECT order_item_id FROM dwh.fact_order_items
) t
UNION ALL
SELECT 'items_dwh_minus_source' AS check_name, COUNT(*) AS diff_rows FROM (
    SELECT order_item_id FROM dwh.fact_order_items
    EXCEPT ALL
    SELECT order_item_id FROM validated.order_items
) t;

-- 3. Currency sums: validated.orders vs dwh.fact_orders
WITH src AS (
    SELECT currency, SUM(total_amount) AS sum_src FROM validated.orders GROUP BY currency
), dst AS (
    SELECT currency, SUM(total_amount) AS sum_dwh FROM dwh.fact_orders GROUP BY currency
)
SELECT COALESCE(src.currency, dst.currency) AS currency,
       src.sum_src, dst.sum_dwh,
       COALESCE(dst.sum_dwh, 0) - COALESCE(src.sum_src, 0) AS diff
FROM src FULL JOIN dst USING (currency)
ORDER BY currency;

-- 4. Currency sums: validated.order_items vs dwh.fact_order_items
WITH src AS (
    SELECT currency, SUM(line_total) AS sum_src FROM validated.order_items GROUP BY currency
), dst AS (
    SELECT currency, SUM(line_total) AS sum_dwh FROM dwh.fact_order_items GROUP BY currency
)
SELECT COALESCE(src.currency, dst.currency) AS currency,
       src.sum_src, dst.sum_dwh,
       COALESCE(dst.sum_dwh, 0) - COALESCE(src.sum_src, 0) AS diff
FROM src FULL JOIN dst USING (currency)
ORDER BY currency;
