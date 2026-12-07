"""Pure-Python data quality validation and classification engine (Lab 05)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pipeline.contract import load_contract

EXPECTED_EXPORT_FILES = (
    "core_customers",
    "core_merchants",
    "core_products",
    "core_orders",
    "core_order_items",
    "api_orders",
    "events",
)


def is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def parse_timestamp(value: Any) -> datetime | None:
    """Parse ISO-8601 timestamp with explicit offset or Z."""
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def parse_decimal(value: Any) -> Decimal | None:
    """Parse finite Decimal/numeric, rejecting float, bool, NaN, Inf."""
    if isinstance(value, (bool, float)) or value is None:
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            d = Decimal(s)
        except InvalidOperation:
            return None
        return d if d.is_finite() else None
    return None


def parse_positive_int(value: Any) -> int | None:
    """Parse integer > 0, rejecting bool and float."""
    if isinstance(value, bool) or isinstance(value, float) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit() or (s.startswith("+") and s[1:].isdigit()):
            v = int(s)
            return v if v > 0 else None
    return None


def verify_export_manifest(export_dir: Path) -> tuple[bool, dict[str, Any], list[str]]:
    """Q01: Verify manifest.json and all 7 JSON files (presence, SHA-256, counts)."""
    errors: list[str] = []
    manifest_path = export_dir / "manifest.json"
    if not manifest_path.exists():
        return False, {}, ["Missing manifest.json"]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {}, [f"Invalid manifest.json: {exc}"]

    files_meta = manifest.get("files")
    if not isinstance(files_meta, dict):
        return False, manifest, ["manifest.files must be an object"]

    for name in EXPECTED_EXPORT_FILES:
        filename = f"{name}.json"
        if filename not in files_meta:
            errors.append(f"Missing {filename} in manifest.files")
            continue
        meta = files_meta[filename]
        fpath = export_dir / filename
        if not fpath.exists():
            errors.append(f"Missing export file: {filename}")
            continue
        raw_bytes = fpath.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != meta.get("sha256"):
            errors.append(f"SHA-256 mismatch for {filename}")
            continue
        try:
            records = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in {filename}: {exc}")
            continue
        expected_rows = meta.get("rows", meta.get("count"))
        if not isinstance(records, list) or len(records) != expected_rows:
            errors.append(f"Count mismatch for {filename}")

    return len(errors) == 0, manifest, errors


@dataclass
class _CandidateRow:
    source_name: str
    source_row_no: int
    raw_payload: dict[str, Any]
    business_key: str | None = None
    normalized: dict[str, Any] | None = None
    decision: str = "accepted"
    reason_codes: list[str] = field(default_factory=list)
    rule_ids: list[str] = field(default_factory=list)

    def reject(self, rule_id: str, reason_code: str) -> None:
        self.decision = "rejected"
        if reason_code not in self.reason_codes:
            self.reason_codes.append(reason_code)
        if rule_id not in self.rule_ids:
            self.rule_ids.append(rule_id)


def _normalize_order(row: dict[str, Any], allowed_currencies: set[str], allowed_statuses: set[str]) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    oid = row.get("order_id")
    cid = row.get("customer_id")
    mid = row.get("merchant_id")
    if not (is_non_empty_str(oid) and is_non_empty_str(cid) and is_non_empty_str(mid)):
        errors.append(("Q02", "INVALID_IDENTIFIER"))

    created_at = parse_timestamp(row.get("created_at"))
    sub = parse_decimal(row.get("subtotal_amount"))
    fee = parse_decimal(row.get("delivery_fee"))
    disc = parse_decimal(row.get("discount_amount"))
    tot = parse_decimal(row.get("total_amount"))
    if created_at is None or sub is None or fee is None or disc is None or tot is None:
        errors.append(("Q03", "INVALID_TYPE_OR_FORMAT"))

    currency = row.get("currency")
    status = row.get("order_status")
    if currency not in allowed_currencies or status not in allowed_statuses:
        errors.append(("Q04", "DOMAIN_VIOLATION"))
    if any(x is not None and x < 0 for x in (sub, fee, disc, tot)):
        errors.append(("Q04", "DOMAIN_VIOLATION"))

    if errors:
        return None, errors

    return {
        "order_id": oid.strip(),
        "customer_id": cid.strip(),
        "merchant_id": mid.strip(),
        "created_at": created_at,
        "order_status": status,
        "currency": currency,
        "subtotal_amount": sub.quantize(Decimal("0.01")),
        "delivery_fee": fee.quantize(Decimal("0.01")),
        "discount_amount": disc.quantize(Decimal("0.01")),
        "total_amount": tot.quantize(Decimal("0.01")),
    }, []


def _normalize_item(row: dict[str, Any], allowed_currencies: set[str]) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    iid = row.get("order_item_id")
    oid = row.get("order_id")
    pid = row.get("product_id")
    if not (is_non_empty_str(iid) and is_non_empty_str(oid) and is_non_empty_str(pid)):
        errors.append(("Q02", "INVALID_IDENTIFIER"))

    qty = parse_positive_int(row.get("quantity"))
    unit_p = parse_decimal(row.get("unit_price"))
    disc = parse_decimal(row.get("line_discount"))
    total = parse_decimal(row.get("line_total"))
    if qty is None or unit_p is None or disc is None or total is None:
        errors.append(("Q03", "INVALID_TYPE_OR_FORMAT"))

    currency = row.get("currency")
    if currency not in allowed_currencies:
        errors.append(("Q04", "DOMAIN_VIOLATION"))
    if any(x is not None and x < 0 for x in (unit_p, disc, total)):
        errors.append(("Q04", "DOMAIN_VIOLATION"))

    if errors:
        return None, errors

    return {
        "order_item_id": iid.strip(),
        "order_id": oid.strip(),
        "product_id": pid.strip(),
        "quantity": qty,
        "unit_price": unit_p.quantize(Decimal("0.01")),
        "line_discount": disc.quantize(Decimal("0.01")),
        "line_total": total.quantize(Decimal("0.01")),
        "currency": currency,
    }, []


def _normalize_event(row: dict[str, Any], allowed_event_types: set[str], expected_version: int) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    eid = row.get("event_id")
    oid = row.get("order_id")
    did = row.get("delivery_id")
    if not (is_non_empty_str(eid) and is_non_empty_str(oid)):
        errors.append(("Q02", "INVALID_IDENTIFIER"))

    occ = parse_timestamp(row.get("occurred_at"))
    avail = parse_timestamp(row.get("available_at"))
    if row.get("occurred_at") is not None and occ is None:
        errors.append(("Q03", "INVALID_TYPE_OR_FORMAT"))
    if row.get("available_at") is not None and avail is None:
        errors.append(("Q03", "INVALID_TYPE_OR_FORMAT"))

    pv = row.get("payload_version")
    et = row.get("event_type")
    if (
        isinstance(pv, bool)
        or pv != expected_version
        or et not in allowed_event_types
        or not is_non_empty_str(did)
        or occ is None
        or avail is None
    ):
        errors.append(("Q08", "INVALID_EVENT_CONTRACT"))

    if errors:
        return None, errors

    return {
        "event_id": eid.strip(),
        "delivery_id": did.strip(),
        "order_id": oid.strip(),
        "event_type": et,
        "occurred_at": occ,
        "available_at": avail,
        "courier_id": row.get("courier_id"),
        "service_zone_id": row.get("service_zone_id"),
        "sequence_no": row.get("sequence_no"),
        "payload_version": pv,
        "source": row.get("source"),
    }, []


def _deduplicate_candidates(
    candidates: list[_CandidateRow],
    key_field: str,
) -> tuple[dict[str, _CandidateRow], int, int]:
    """Apply Q05 (exact duplicate) and Q06 (conflicting duplicate)."""
    groups: dict[str, list[_CandidateRow]] = {}
    for c in candidates:
        if c.decision == "accepted" and c.normalized is not None:
            key = c.normalized[key_field]
            groups.setdefault(key, []).append(c)

    accepted_by_key: dict[str, _CandidateRow] = {}
    dup_count = 0
    conflict_count = 0

    for key, rows in groups.items():
        rows.sort(key=lambda r: (r.source_name, r.source_row_no))
        first = rows[0]
        if len(rows) == 1:
            accepted_by_key[key] = first
            continue

        all_equal = all(r.normalized == first.normalized for r in rows[1:])
        if all_equal:
            accepted_by_key[key] = first
            for dup in rows[1:]:
                dup.decision = "duplicate"
                dup.reason_codes = ["EXACT_DUPLICATE"]
                dup.rule_ids = ["Q05"]
                dup_count += 1
        else:
            for r in rows:
                r.reject("Q06", "CONFLICTING_DUPLICATE")
                conflict_count += 1

    return accepted_by_key, dup_count, conflict_count


def validate_dataset(
    orders_sources: dict[str, list[dict[str, Any]]],
    order_items_sources: dict[str, list[dict[str, Any]]],
    events_sources: dict[str, list[dict[str, Any]]],
    *,
    core_customers: set[str] | None = None,
    core_merchants: set[str] | None = None,
    core_products: set[str] | None = None,
    reference_time: datetime | None = None,
    contract: dict[str, Any] | None = None,
    expected_event_rows: int | None = None,
    manifest_errors: list[str] | None = None,
) -> dict[str, Any]:
    """Validate and classify orders, order_items, and delivery_events."""
    cfg = contract or load_contract()
    allowed = cfg["allowed_values"]
    allowed_currencies = set(allowed["currencies"])
    allowed_statuses = set(allowed["order_statuses"])
    allowed_event_types = set(allowed["event_types"])
    expected_pv = int(allowed["payload_version"])
    tolerance = Decimal(str(allowed["amount_tolerance"]))
    freshness_days = int(allowed["freshness_max_days"])

    rule_counts: dict[str, int] = {r["rule_id"]: 0 for r in cfg["rules"]}
    block_reasons: list[str] = list(manifest_errors or [])
    if block_reasons:
        rule_counts["Q01"] = len(block_reasons)

    # Check fixture expected_event_rows if provided (Q01)
    total_event_input = sum(len(v) for v in events_sources.values())
    if expected_event_rows is not None and total_event_input != expected_event_rows:
        msg = f"Expected {expected_event_rows} events, got {total_event_input}"
        block_reasons.append(msg)
        rule_counts["Q01"] += 1

    # 1. Row-level checks (Q02, Q03, Q04, Q08)
    order_rows: list[_CandidateRow] = []
    for src, rows in orders_sources.items():
        for idx, raw in enumerate(rows, start=1):
            c = _CandidateRow(src, idx, raw, business_key=str(raw.get("order_id")) if raw.get("order_id") is not None else None)
            norm, errs = _normalize_order(raw, allowed_currencies, allowed_statuses)
            if errs:
                for rid, rcode in errs:
                    c.reject(rid, rcode)
            else:
                c.normalized = norm
            order_rows.append(c)

    item_rows: list[_CandidateRow] = []
    for src, rows in order_items_sources.items():
        for idx, raw in enumerate(rows, start=1):
            c = _CandidateRow(src, idx, raw, business_key=str(raw.get("order_item_id")) if raw.get("order_item_id") is not None else None)
            norm, errs = _normalize_item(raw, allowed_currencies)
            if errs:
                for rid, rcode in errs:
                    c.reject(rid, rcode)
            else:
                c.normalized = norm
            item_rows.append(c)

    event_rows: list[_CandidateRow] = []
    for src, rows in events_sources.items():
        for idx, raw in enumerate(rows, start=1):
            c = _CandidateRow(src, idx, raw, business_key=str(raw.get("event_id")) if raw.get("event_id") is not None else None)
            norm, errs = _normalize_event(raw, allowed_event_types, expected_pv)
            if errs:
                for rid, rcode in errs:
                    c.reject(rid, rcode)
            else:
                c.normalized = norm
            event_rows.append(c)

    # 2. Deduplication & Conflict groups (Q05, Q06)
    acc_orders, o_dup, o_conf = _deduplicate_candidates(order_rows, "order_id")
    acc_items, i_dup, i_conf = _deduplicate_candidates(item_rows, "order_item_id")
    acc_events, e_dup, e_conf = _deduplicate_candidates(event_rows, "event_id")

    rule_counts["Q05"] = o_dup + i_dup + e_dup
    rule_counts["Q06"] = o_conf + i_conf + e_conf

    # Track all order_ids seen in input (including rejected ones) for PARENT_REJECTED diagnostic
    rejected_order_ids = {
        c.normalized["order_id"] if c.normalized else c.business_key
        for c in order_rows
        if c.decision == "rejected" and (c.normalized or c.business_key)
    }

    # 3. Referential integrity (Q07) on accepted candidates
    if core_customers is not None or core_merchants is not None:
        for oid in list(acc_orders.keys()):
            c = acc_orders[oid]
            assert c.normalized is not None
            bad_cust = core_customers is not None and c.normalized["customer_id"] not in core_customers
            bad_merch = core_merchants is not None and c.normalized["merchant_id"] not in core_merchants
            if bad_cust or bad_merch:
                c.reject("Q07", "BROKEN_REFERENCE")
                del acc_orders[oid]
                rejected_order_ids.add(oid)

    accepted_order_ids = set(acc_orders.keys())

    for iid in list(acc_items.keys()):
        c = acc_items[iid]
        assert c.normalized is not None
        oid = c.normalized["order_id"]
        pid = c.normalized["product_id"]
        if oid not in accepted_order_ids:
            reason = "PARENT_REJECTED" if oid in rejected_order_ids else "BROKEN_REFERENCE"
            c.reject("Q07", reason)
            del acc_items[iid]
        elif core_products is not None and pid not in core_products:
            c.reject("Q07", "BROKEN_REFERENCE")
            del acc_items[iid]

    for eid in list(acc_events.keys()):
        c = acc_events[eid]
        assert c.normalized is not None
        oid = c.normalized["order_id"]
        if oid not in accepted_order_ids:
            reason = "PARENT_REJECTED" if oid in rejected_order_ids else "BROKEN_REFERENCE"
            c.reject("Q07", reason)
            del acc_events[eid]

    # Count row-level rule hits across all rows
    all_rows = order_rows + item_rows + event_rows
    for c in all_rows:
        for rid in c.rule_ids:
            if rid in ("Q02", "Q03", "Q04", "Q07", "Q08"):
                rule_counts[rid] += 1

    # 4. Diagnostics / Warnings (Q09, Q10)
    warn_details: dict[str, Any] = {}
    q09_mismatches = 0
    for c in acc_orders.values():
        n = c.normalized
        assert n is not None
        calc = n["subtotal_amount"] + n["delivery_fee"] - n["discount_amount"]
        if abs(n["total_amount"] - calc) > tolerance:
            q09_mismatches += 1
    rule_counts["Q09"] = q09_mismatches
    if q09_mismatches > 0:
        warn_details["Q09"] = {"mismatched_orders": q09_mismatches}

    q10_stale = 0
    if reference_time is not None and acc_events:
        max_avail = max(c.normalized["available_at"] for c in acc_events.values() if c.normalized is not None)
        age = reference_time.astimezone(timezone.utc) - max_avail
        if age > timedelta(days=freshness_days):
            q10_stale = 1
            warn_details["Q10"] = {
                "max_available_at": max_avail.isoformat(),
                "reference_time": reference_time.isoformat(),
                "age_days": round(age.total_seconds() / 86400, 2),
            }
    rule_counts["Q10"] = q10_stale

    # 5. Check zero-accepted-keys block condition for non-empty entities
    if order_rows and not acc_orders:
        block_reasons.append("No accepted orders remaining for non-empty orders input")
    if item_rows and not acc_items:
        block_reasons.append("No accepted order_items remaining for non-empty order_items input")
    if event_rows and not acc_events:
        block_reasons.append("No accepted delivery_events remaining for non-empty delivery_events input")

    if block_reasons:
        status = "BLOCKED"
    elif q09_mismatches > 0 or q10_stale > 0:
        status = "WARN"
    else:
        status = "PASS"

    def _counts(rows: list[_CandidateRow]) -> dict[str, int]:
        return {
            "input": len(rows),
            "accepted": sum(1 for r in rows if r.decision == "accepted"),
            "rejected": sum(1 for r in rows if r.decision == "rejected"),
            "duplicate": sum(1 for r in rows if r.decision == "duplicate"),
        }

    row_decisions = [
        {
            "source_name": c.source_name,
            "source_row_no": c.source_row_no,
            "business_key": c.business_key,
            "decision": c.decision,
            "reason_codes": c.reason_codes,
        }
        for c in all_rows
    ]

    quarantine_records = [
        {
            "source_name": c.source_name,
            "source_row_no": c.source_row_no,
            "payload": c.raw_payload,
            "reason_codes": c.reason_codes,
        }
        for c in all_rows
        if c.decision == "rejected"
    ]

    rule_results = {
        r["rule_id"]: {
            "severity": r["severity"],
            "failed_count": rule_counts[r["rule_id"]],
            "details": warn_details.get(r["rule_id"]),
        }
        for r in cfg["rules"]
    }

    return {
        "status": status,
        "block_reasons": block_reasons,
        "summary": {
            "orders": _counts(order_rows),
            "order_items": _counts(item_rows),
            "delivery_events": _counts(event_rows),
        },
        "accepted_orders": [c.normalized for c in acc_orders.values()],
        "accepted_items": [c.normalized for c in acc_items.values()],
        "accepted_events": [
            {**c.normalized, "raw_payload": c.raw_payload}
            for c in acc_events.values()
        ],
        "row_decisions": row_decisions,
        "quarantine_records": quarantine_records,
        "rule_results": rule_results,
    }
