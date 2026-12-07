"""PostgreSQL persistence for Lab 05 quality audit, quarantine, and validated tables."""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return str(obj)
    raise TypeError(type(obj).__name__)


def _to_jsonb(value: Any) -> Jsonb:
    return Jsonb(json.loads(json.dumps(value, default=_json_default)))


def register_running(
    dsn: str,
    run_id: str,
    student_id: str,
    scope: str,
    reference_time: datetime,
    contract_version: str,
    source_manifest: dict[str, Any],
) -> None:
    """Insert initial RUNNING record into quality.runs."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            """
            INSERT INTO quality.runs (
                run_id, student_id, scope, reference_time, contract_version,
                status, source_manifest
            ) VALUES (%s, %s, %s, %s, %s, 'RUNNING', %s)
            """,
            (run_id, student_id, scope, reference_time, contract_version, _to_jsonb(source_manifest)),
        )


def mark_failed(dsn: str, run_id: str, error_code: str) -> None:
    """Record FAILED status in quality.runs outside rolled-back transaction."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            """
            UPDATE quality.runs
            SET status = 'FAILED', finished_at = clock_timestamp(), error_code = %s
            WHERE run_id = %s
            """,
            (error_code[:160], run_id),
        )


def persist_results(
    dsn: str,
    run_id: str,
    scope: str,
    report: dict[str, Any],
    *,
    fail_before_commit: bool = False,
) -> None:
    """Persist decisions, rule_results, quarantine, and (for project PASS/WARN) replace validated.*."""
    status = report["status"]
    should_publish = scope == "project" and status in ("PASS", "WARN")

    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                # 1. quality.row_decisions
                if report["row_decisions"]:
                    cur.executemany(
                        """
                        INSERT INTO quality.row_decisions (
                            run_id, source_name, source_row_no, business_key, decision, reason_codes
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        [
                            (
                                run_id,
                                d["source_name"],
                                d["source_row_no"],
                                d["business_key"],
                                d["decision"],
                                _to_jsonb(d["reason_codes"]),
                            )
                            for d in report["row_decisions"]
                        ],
                    )

                # 2. quality.rule_results
                cur.executemany(
                    """
                    INSERT INTO quality.rule_results (
                        run_id, rule_id, severity, failed_count, details
                    ) VALUES (%s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            run_id,
                            rid,
                            r["severity"],
                            r["failed_count"],
                            _to_jsonb(r["details"]) if r["details"] is not None else None,
                        )
                        for rid, r in report["rule_results"].items()
                    ],
                )

                # 3. quarantine.records
                if report["quarantine_records"]:
                    cur.executemany(
                        """
                        INSERT INTO quarantine.records (
                            run_id, source_name, source_row_no, payload, reason_codes
                        ) VALUES (%s, %s, %s, %s, %s)
                        """,
                        [
                            (
                                run_id,
                                q["source_name"],
                                q["source_row_no"],
                                _to_jsonb(q["payload"]),
                                _to_jsonb(q["reason_codes"]),
                            )
                            for q in report["quarantine_records"]
                        ],
                    )

                # 4. Transactional replacement of validated.* (children before parents on delete; parents before children on insert)
                if should_publish:
                    cur.execute("DELETE FROM validated.delivery_events")
                    cur.execute("DELETE FROM validated.order_items")
                    cur.execute("DELETE FROM validated.orders")

                    if report["accepted_orders"]:
                        cur.executemany(
                            """
                            INSERT INTO validated.orders (
                                order_id, customer_id, merchant_id, created_at, order_status,
                                currency, subtotal_amount, delivery_fee, discount_amount,
                                total_amount, quality_run_id
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            [
                                (
                                    o["order_id"],
                                    o["customer_id"],
                                    o["merchant_id"],
                                    o["created_at"],
                                    o["order_status"],
                                    o["currency"],
                                    o["subtotal_amount"],
                                    o["delivery_fee"],
                                    o["discount_amount"],
                                    o["total_amount"],
                                    run_id,
                                )
                                for o in report["accepted_orders"]
                            ],
                        )

                    if report["accepted_items"]:
                        cur.executemany(
                            """
                            INSERT INTO validated.order_items (
                                order_item_id, order_id, product_id, quantity,
                                unit_price, line_discount, line_total, currency, quality_run_id
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            [
                                (
                                    i["order_item_id"],
                                    i["order_id"],
                                    i["product_id"],
                                    i["quantity"],
                                    i["unit_price"],
                                    i["line_discount"],
                                    i["line_total"],
                                    i["currency"],
                                    run_id,
                                )
                                for i in report["accepted_items"]
                            ],
                        )

                    if report["accepted_events"]:
                        cur.executemany(
                            """
                            INSERT INTO validated.delivery_events (
                                event_id, delivery_id, order_id, event_type,
                                occurred_at, available_at, courier_id, service_zone_id,
                                payload_version, payload, quality_run_id
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            [
                                (
                                    e["event_id"],
                                    e["delivery_id"],
                                    e["order_id"],
                                    e["event_type"],
                                    e["occurred_at"],
                                    e["available_at"],
                                    e.get("courier_id"),
                                    e.get("service_zone_id"),
                                    e["payload_version"],
                                    _to_jsonb(e["raw_payload"]),
                                    run_id,
                                )
                                for e in report["accepted_events"]
                            ],
                        )

            if fail_before_commit:
                raise RuntimeError("INJECTED_BEFORE_COMMIT")

            err_code = "BLOCKED_BY_QUALITY_RULES" if status == "BLOCKED" else None
            conn.execute(
                """
                UPDATE quality.runs
                SET status = %s, finished_at = clock_timestamp(), error_code = %s
                WHERE run_id = %s
                """,
                (status, err_code, run_id),
            )
