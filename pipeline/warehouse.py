"""DWH loader with SCD Type 1 (dim_product), SCD Type 2 (dim_customer), and idempotent UPSERTs (Lab 06)."""
from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

KYIV_TZ = ZoneInfo("Europe/Kyiv")


def parse_ts(value: str) -> datetime:
    s = value.strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp without timezone: {value}")
    return dt.astimezone(timezone.utc)


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in ("true", "1", "t", "yes"):
        return True
    if s in ("false", "0", "f", "no"):
        return False
    raise ValueError(f"Invalid boolean: {value}")


def normalize_city(value: str | None) -> str | None:
    if value is None:
        return None
    s = value.strip()
    return s if s else None


def to_kyiv_date(dt: datetime):
    return dt.astimezone(KYIV_TZ).date()


def run_baseline(dsn: str, student_id: str) -> dict[str, Any]:
    """Load/refresh DWH baseline from core.* and validated.* idempotently."""
    prefix = f"{student_id}-%"
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.transaction():
            # 0. Guard against disappeared keys in validated snapshot
            missing_orders = conn.execute(
                """
                SELECT f.order_id FROM dwh.fact_orders f
                LEFT JOIN validated.orders v ON v.order_id = f.order_id
                WHERE v.order_id IS NULL
                LIMIT 5
                """
            ).fetchall()
            if missing_orders:
                raise RuntimeError(f"SNAPSHOT_KEY_DISAPPEARED:orders:{[r['order_id'] for r in missing_orders]}")

            missing_items = conn.execute(
                """
                SELECT f.order_item_id FROM dwh.fact_order_items f
                LEFT JOIN validated.order_items v ON v.order_item_id = f.order_item_id
                WHERE v.order_item_id IS NULL
                LIMIT 5
                """
            ).fetchall()
            if missing_items:
                raise RuntimeError(f"SNAPSHOT_KEY_DISAPPEARED:order_items:{[r['order_item_id'] for r in missing_items]}")

            # 1. dim_merchant (insert missing only; preserve surrogate keys)
            m_res = conn.execute(
                """
                INSERT INTO dwh.dim_merchant (merchant_id, merchant_name, city)
                SELECT merchant_id, merchant_name, NULLIF(TRIM(city), '')
                FROM core.merchants
                WHERE merchant_id LIKE %s
                ON CONFLICT (merchant_id) DO NOTHING
                RETURNING merchant_id
                """,
                (prefix,),
            ).fetchall()

            # 2. dim_product (insert missing only; never overwrite newer Type 1 delta)
            p_res = conn.execute(
                """
                INSERT INTO dwh.dim_product (product_id, merchant_id, product_name, unit_price_uah, is_active, source_version_at)
                SELECT product_id, merchant_id, product_name, unit_price_uah, is_active, '-infinity'::timestamptz
                FROM core.products
                WHERE product_id LIKE %s
                ON CONFLICT (product_id) DO NOTHING
                RETURNING product_id
                """,
                (prefix,),
            ).fetchall()

            # 3. dim_customer (initial SCD Type 2 version for customers not yet in DWH)
            c_res = conn.execute(
                """
                INSERT INTO dwh.dim_customer (customer_id, full_name, city, valid_from, valid_to, is_current)
                SELECT c.customer_id, c.full_name, NULLIF(TRIM(c.city), ''), '-infinity'::timestamptz, NULL, true
                FROM core.customers c
                WHERE c.customer_id LIKE %s
                  AND NOT EXISTS (
                      SELECT 1 FROM dwh.dim_customer d WHERE d.customer_id = c.customer_id
                  )
                RETURNING customer_id
                """,
                (prefix,),
            ).fetchall()

            # 4. dim_date covering full range of validated.orders in Europe/Kyiv
            bounds = conn.execute(
                """
                SELECT
                    MIN((created_at AT TIME ZONE 'Europe/Kyiv')::date) AS min_d,
                    MAX((created_at AT TIME ZONE 'Europe/Kyiv')::date) AS max_d
                FROM validated.orders
                WHERE order_id LIKE %s
                """,
                (prefix,),
            ).fetchone()
            dates_inserted = 0
            if bounds and bounds["min_d"] is not None:
                cur_d = bounds["min_d"]
                date_rows = []
                while cur_d <= bounds["max_d"]:
                    date_rows.append((cur_d, cur_d.year, cur_d.month, cur_d.day))
                    cur_d += timedelta(days=1)
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO dwh.dim_date (date_key, calendar_year, calendar_month, day_of_month)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (date_key) DO NOTHING
                        """,
                        date_rows,
                    )
                    dates_inserted = cur.rowcount

            # 5. Verify 1-to-1 temporal match for validated.orders -> dim_customer, dim_merchant, dim_date
            unmatched_orders = conn.execute(
                """
                SELECT o.order_id, o.customer_id, o.merchant_id, o.created_at,
                       COUNT(c.customer_key) AS cust_matches,
                       COUNT(m.merchant_key) AS merch_matches
                FROM validated.orders o
                LEFT JOIN dwh.dim_customer c
                  ON o.customer_id = c.customer_id
                 AND o.created_at >= c.valid_from
                 AND o.created_at < COALESCE(c.valid_to, 'infinity'::timestamptz)
                LEFT JOIN dwh.dim_merchant m
                  ON o.merchant_id = m.merchant_id
                WHERE o.order_id LIKE %s
                GROUP BY o.order_id, o.customer_id, o.merchant_id, o.created_at
                HAVING COUNT(c.customer_key) <> 1 OR COUNT(m.merchant_key) <> 1
                LIMIT 5
                """,
                (prefix,),
            ).fetchall()
            if unmatched_orders:
                raise RuntimeError(f"AMBIGUOUS_OR_MISSING_DIM_FOR_ORDERS:{unmatched_orders}")

            # 6. UPSERT dwh.fact_orders (warehouse_modified_at changes only when business fields/keys change)
            fo_res = conn.execute(
                """
                INSERT INTO dwh.fact_orders (
                    order_id, customer_key, merchant_key, date_key, created_at,
                    order_status, currency, subtotal_amount, delivery_fee,
                    discount_amount, total_amount, warehouse_modified_at
                )
                SELECT
                    o.order_id,
                    c.customer_key,
                    m.merchant_key,
                    (o.created_at AT TIME ZONE 'Europe/Kyiv')::date AS date_key,
                    o.created_at,
                    o.order_status,
                    o.currency,
                    o.subtotal_amount,
                    o.delivery_fee,
                    o.discount_amount,
                    o.total_amount,
                    clock_timestamp()
                FROM validated.orders o
                JOIN dwh.dim_customer c
                  ON o.customer_id = c.customer_id
                 AND o.created_at >= c.valid_from
                 AND o.created_at < COALESCE(c.valid_to, 'infinity'::timestamptz)
                JOIN dwh.dim_merchant m
                  ON o.merchant_id = m.merchant_id
                WHERE o.order_id LIKE %s
                ON CONFLICT (order_id) DO UPDATE SET
                    customer_key = EXCLUDED.customer_key,
                    merchant_key = EXCLUDED.merchant_key,
                    date_key = EXCLUDED.date_key,
                    created_at = EXCLUDED.created_at,
                    order_status = EXCLUDED.order_status,
                    currency = EXCLUDED.currency,
                    subtotal_amount = EXCLUDED.subtotal_amount,
                    delivery_fee = EXCLUDED.delivery_fee,
                    discount_amount = EXCLUDED.discount_amount,
                    total_amount = EXCLUDED.total_amount,
                    warehouse_modified_at = clock_timestamp()
                WHERE (
                    dwh.fact_orders.customer_key,
                    dwh.fact_orders.merchant_key,
                    dwh.fact_orders.date_key,
                    dwh.fact_orders.created_at,
                    dwh.fact_orders.order_status,
                    dwh.fact_orders.currency,
                    dwh.fact_orders.subtotal_amount,
                    dwh.fact_orders.delivery_fee,
                    dwh.fact_orders.discount_amount,
                    dwh.fact_orders.total_amount
                ) IS DISTINCT FROM (
                    EXCLUDED.customer_key,
                    EXCLUDED.merchant_key,
                    EXCLUDED.date_key,
                    EXCLUDED.created_at,
                    EXCLUDED.order_status,
                    EXCLUDED.currency,
                    EXCLUDED.subtotal_amount,
                    EXCLUDED.delivery_fee,
                    EXCLUDED.discount_amount,
                    EXCLUDED.total_amount
                )
                RETURNING order_id
                """,
                (prefix,),
            ).fetchall()

            # 7. Verify 1-to-1 match for validated.order_items -> fact_orders & dim_product
            unmatched_items = conn.execute(
                """
                SELECT i.order_item_id, i.order_id, i.product_id
                FROM validated.order_items i
                LEFT JOIN dwh.fact_orders f ON i.order_id = f.order_id
                LEFT JOIN dwh.dim_product p ON i.product_id = p.product_id
                WHERE i.order_item_id LIKE %s
                  AND (f.order_id IS NULL OR p.product_key IS NULL)
                LIMIT 5
                """,
                (prefix,),
            ).fetchall()
            if unmatched_items:
                raise RuntimeError(f"MISSING_PARENT_FOR_ITEMS:{unmatched_items}")

            # 8. UPSERT dwh.fact_order_items (only updates if values actually changed)
            fi_res = conn.execute(
                """
                INSERT INTO dwh.fact_order_items (
                    order_item_id, order_id, customer_key, merchant_key, product_key,
                    date_key, quantity, unit_price, line_discount, line_total, currency
                )
                SELECT
                    i.order_item_id,
                    f.order_id,
                    f.customer_key,
                    f.merchant_key,
                    p.product_key,
                    f.date_key,
                    i.quantity,
                    i.unit_price,
                    i.line_discount,
                    i.line_total,
                    i.currency
                FROM validated.order_items i
                JOIN dwh.fact_orders f ON i.order_id = f.order_id
                JOIN dwh.dim_product p ON i.product_id = p.product_id
                WHERE i.order_item_id LIKE %s
                ON CONFLICT (order_item_id) DO UPDATE SET
                    order_id = EXCLUDED.order_id,
                    customer_key = EXCLUDED.customer_key,
                    merchant_key = EXCLUDED.merchant_key,
                    product_key = EXCLUDED.product_key,
                    date_key = EXCLUDED.date_key,
                    quantity = EXCLUDED.quantity,
                    unit_price = EXCLUDED.unit_price,
                    line_discount = EXCLUDED.line_discount,
                    line_total = EXCLUDED.line_total,
                    currency = EXCLUDED.currency
                WHERE (
                    dwh.fact_order_items.order_id,
                    dwh.fact_order_items.customer_key,
                    dwh.fact_order_items.merchant_key,
                    dwh.fact_order_items.product_key,
                    dwh.fact_order_items.date_key,
                    dwh.fact_order_items.quantity,
                    dwh.fact_order_items.unit_price,
                    dwh.fact_order_items.line_discount,
                    dwh.fact_order_items.line_total,
                    dwh.fact_order_items.currency
                ) IS DISTINCT FROM (
                    EXCLUDED.order_id,
                    EXCLUDED.customer_key,
                    EXCLUDED.merchant_key,
                    EXCLUDED.product_key,
                    EXCLUDED.date_key,
                    EXCLUDED.quantity,
                    EXCLUDED.unit_price,
                    EXCLUDED.line_discount,
                    EXCLUDED.line_total,
                    EXCLUDED.currency
                )
                RETURNING order_item_id
                """,
                (prefix,),
            ).fetchall()

            totals = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM dwh.dim_customer) AS dim_customer_rows,
                    (SELECT COUNT(*) FROM dwh.dim_merchant) AS dim_merchant_rows,
                    (SELECT COUNT(*) FROM dwh.dim_product) AS dim_product_rows,
                    (SELECT COUNT(*) FROM dwh.dim_date) AS dim_date_rows,
                    (SELECT COUNT(*) FROM dwh.fact_orders) AS fact_orders_rows,
                    (SELECT COUNT(*) FROM dwh.fact_order_items) AS fact_order_items_rows
                """
            ).fetchone()

    return {
        "mode": "baseline",
        "student_id": student_id,
        "inserted": {
            "dim_merchant": len(m_res),
            "dim_product": len(p_res),
            "dim_customer": len(c_res),
            "dim_date": dates_inserted,
            "fact_orders_upserted": len(fo_res),
            "fact_order_items_upserted": len(fi_res),
        },
        "dwh_totals": dict(totals),
    }


def apply_changes(dsn: str, student_id: str, changes_dir: Path) -> dict[str, Any]:
    """Apply SCD Type 1 (products_delta.csv) and SCD Type 2 (customers_delta.csv)."""
    products_csv = changes_dir / "products_delta.csv"
    customers_csv = changes_dir / "customers_delta.csv"
    if not products_csv.exists() or not customers_csv.exists():
        raise FileNotFoundError(f"Missing delta CSV files in {changes_dir}")

    with products_csv.open(encoding="utf-8") as f:
        prod_rows = list(csv.DictReader(f))
    prod_rows.sort(key=lambda r: parse_ts(r["updated_at"]))

    with customers_csv.open(encoding="utf-8") as f:
        cust_rows = list(csv.DictReader(f))
    cust_rows.sort(key=lambda r: parse_ts(r["updated_at"]))

    prod_stats = {"total": len(prod_rows), "updated": 0, "unchanged_or_older": 0, "unmatched": []}
    cust_stats = {"total": len(cust_rows), "new_versions": 0, "unchanged_city": 0, "idempotent_repeat": 0, "out_of_order": [], "unmatched": []}

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.transaction():
            # 1. SCD Type 1 for dim_product
            for row in prod_rows:
                pid = row["product_id"].strip()
                updated_at = parse_ts(row["updated_at"])
                new_price = Decimal(row["unit_price_uah"].strip()).quantize(Decimal("0.01"))
                new_active = parse_bool(row["is_active"])

                existing = conn.execute(
                    """
                    SELECT product_key, unit_price_uah, is_active,
                           NULLIF(source_version_at, '-infinity'::timestamptz) AS source_version_at
                    FROM dwh.dim_product
                    WHERE product_id = %s
                    """,
                    (pid,),
                ).fetchone()
                if not existing:
                    prod_stats["unmatched"].append(pid)
                    continue

                cur_ver = existing["source_version_at"]
                if cur_ver is None or updated_at > cur_ver:
                    conn.execute(
                        """
                        UPDATE dwh.dim_product
                        SET unit_price_uah = %s, is_active = %s, source_version_at = %s
                        WHERE product_key = %s
                        """,
                        (new_price, new_active, updated_at, existing["product_key"]),
                    )
                    prod_stats["updated"] += 1
                elif updated_at == cur_ver:
                    if existing["unit_price_uah"] != new_price or existing["is_active"] != new_active:
                        raise RuntimeError(f"PRODUCT_VERSION_CONFLICT:{pid}:{updated_at.isoformat()}")
                    prod_stats["unchanged_or_older"] += 1
                else:
                    prod_stats["unchanged_or_older"] += 1

            # 2. SCD Type 2 for dim_customer
            for row in cust_rows:
                cid = row["customer_id"].strip()
                updated_at = parse_ts(row["updated_at"])
                new_city = normalize_city(row.get("city"))
                full_name = row["full_name"].strip()

                all_versions = conn.execute(
                    """
                    SELECT customer_key, full_name, city,
                           NULLIF(valid_from, '-infinity'::timestamptz) AS valid_from,
                           valid_to, is_current
                    FROM dwh.dim_customer
                    WHERE customer_id = %s
                    ORDER BY valid_from NULLS FIRST
                    """,
                    (cid,),
                ).fetchall()
                if not all_versions:
                    cust_stats["unmatched"].append(cid)
                    continue

                # Check if exact (customer_id, updated_at) version already exists
                same_ts = [v for v in all_versions if v["valid_from"] == updated_at]
                if same_ts:
                    if same_ts[0]["city"] != new_city:
                        raise RuntimeError(f"CUSTOMER_SCD_CONFLICT:{cid}:{updated_at.isoformat()}")
                    cust_stats["idempotent_repeat"] += 1
                    continue

                current = next((v for v in all_versions if v["is_current"]), None)
                if current is None:
                    raise RuntimeError(f"NO_CURRENT_VERSION:{cid}")

                if current["valid_from"] is not None and updated_at < current["valid_from"]:
                    cust_stats["out_of_order"].append({"customer_id": cid, "updated_at": updated_at.isoformat()})
                    continue

                if current["city"] == new_city:
                    cust_stats["unchanged_city"] += 1
                    continue

                # Close current version and insert new version in same transaction
                conn.execute(
                    """
                    UPDATE dwh.dim_customer
                    SET valid_to = %s, is_current = false
                    WHERE customer_key = %s
                    """,
                    (updated_at, current["customer_key"]),
                )
                conn.execute(
                    """
                    INSERT INTO dwh.dim_customer (
                        customer_id, full_name, city, valid_from, valid_to, is_current
                    ) VALUES (%s, %s, %s, %s, NULL, true)
                    """,
                    (cid, full_name, new_city, updated_at),
                )
                cust_stats["new_versions"] += 1

            totals = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM dwh.dim_customer) AS dim_customer_rows,
                    (SELECT COUNT(*) FROM dwh.dim_customer WHERE is_current) AS dim_customer_current,
                    (SELECT COUNT(*) FROM dwh.dim_product) AS dim_product_rows
                """
            ).fetchone()

    return {
        "mode": "changes",
        "student_id": student_id,
        "changes_dir": str(changes_dir),
        "products_delta": prod_stats,
        "customers_delta": cust_stats,
        "dwh_totals": dict(totals),
    }


def run_warehouse(dsn: str, student_id: str, changes_dir: Path | None = None) -> dict[str, Any]:
    if changes_dir is not None:
        return apply_changes(dsn, student_id, changes_dir)
    return run_baseline(dsn, student_id)
