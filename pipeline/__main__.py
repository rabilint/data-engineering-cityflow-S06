"""CLI entry point for CityFlow data quality pipeline (`python -m pipeline quality ...`)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from pipeline.contract import load_contract
from pipeline.db import mark_failed, persist_results, register_running
from pipeline.validator import parse_timestamp, validate_dataset, verify_export_manifest
from pipeline.warehouse import run_warehouse


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def _run_quality(args: argparse.Namespace) -> int:
    ref_dt = parse_timestamp(args.reference_time)
    if ref_dt is None:
        print("Error: --reference-time must be an ISO-8601 timestamp with offset or Z.", file=sys.stderr)
        return 1

    input_dir = Path(args.input)
    if not input_dir.exists():
        alt = Path("lab5") / args.input
        if alt.exists():
            input_dir = alt

    contract = load_contract()
    contract_version = contract["contract_version"]
    run_id = str(uuid.uuid4())

    ok_manifest, manifest, manifest_errors = verify_export_manifest(input_dir)

    orders_sources: dict[str, list[dict[str, Any]]] = {}
    items_sources: dict[str, list[dict[str, Any]]] = {}
    events_sources: dict[str, list[dict[str, Any]]] = {}
    core_customers: set[str] | None = None
    core_merchants: set[str] | None = None
    core_products: set[str] | None = None

    if ok_manifest:
        core_customers = {r["customer_id"] for r in _load_json_list(input_dir / "core_customers.json") if "customer_id" in r}
        core_merchants = {r["merchant_id"] for r in _load_json_list(input_dir / "core_merchants.json") if "merchant_id" in r}
        core_products = {r["product_id"] for r in _load_json_list(input_dir / "core_products.json") if "product_id" in r}
        orders_sources = {
            "core_orders": _load_json_list(input_dir / "core_orders.json"),
            "api_orders": _load_json_list(input_dir / "api_orders.json"),
        }
        items_sources = {
            "core_order_items": _load_json_list(input_dir / "core_order_items.json"),
        }
        events_sources = {
            "events": _load_json_list(input_dir / "events.json"),
        }

    report = validate_dataset(
        orders_sources,
        items_sources,
        events_sources,
        core_customers=core_customers,
        core_merchants=core_merchants,
        core_products=core_products,
        reference_time=ref_dt,
        contract=contract,
        manifest_errors=manifest_errors if not ok_manifest else None,
    )

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{run_id}.json"

    if not args.dry_run:
        dsn = os.environ.get("DATABASE_URL", "")
        if not dsn:
            print("Error: DATABASE_URL is not set (use --dry-run to skip DB).", file=sys.stderr)
            return 1
        register_running(dsn, run_id, args.student, args.scope, ref_dt, contract_version, manifest)
        try:
            persist_results(
                dsn,
                run_id,
                args.scope,
                report,
                fail_before_commit=args.fail_before_commit,
            )
        except Exception as exc:
            mark_failed(dsn, run_id, type(exc).__name__)
            out = {
                "run_id": run_id,
                "student_id": args.student,
                "status": "FAILED",
                "error_code": type(exc).__name__,
                "report_path": str(report_path),
            }
            report_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 1

    out = {
        "run_id": run_id,
        "student_id": args.student,
        "scope": args.scope,
        "dry_run": args.dry_run,
        "contract_version": contract_version,
        "reference_time": args.reference_time,
        "status": report["status"],
        "block_reasons": report["block_reasons"],
        "summary": report["summary"],
        "rule_results": report["rule_results"],
        "report_path": str(report_path),
    }
    report_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if report["status"] in ("PASS", "WARN") else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    qp = sub.add_parser("quality", help="Run data quality checks and publish validated tables.")
    qp.add_argument("--student", required=True)
    qp.add_argument("--input", required=True)
    qp.add_argument("--reference-time", required=True)
    qp.add_argument("--scope", choices=["project", "test"], default="project")
    qp.add_argument("--dry-run", action="store_true")
    qp.add_argument("--fail-before-commit", action="store_true")
    qp.add_argument("--report-dir", default="lab5/runtime/reports")

    wp = sub.add_parser("warehouse", help="Load baseline or SCD changes into dwh tables.")
    wp.add_argument("--student", required=True)
    wp.add_argument("--changes", default=None)

    args = parser.parse_args()
    if args.command == "quality":
        return _run_quality(args)
    if args.command == "warehouse":
        dsn = os.environ.get("DATABASE_URL", "")
        if not dsn:
            print("Error: DATABASE_URL is not set.", file=sys.stderr)
            return 1
        changes_dir = Path(args.changes) if args.changes else None
        res = run_warehouse(dsn, args.student, changes_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
