"""Pure-Python quality validation tests (no DB required) for Lab 05."""
from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path

from pipeline.validator import parse_timestamp, validate_dataset

FIXTURE_DIR = Path(__file__).resolve().parent.parent.parent / "lab5" / "lab05" / "test_data" / "S06"


def _load_fixture(name: str) -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def test_normal_fixture():
    data = _load_fixture("normal.json")
    expected = _load_fixture("expected.json")["normal"]

    res = validate_dataset(
        {"orders": data["orders"]},
        {},
        {"events": data["events"]},
        reference_time=parse_timestamp(data["reference_time"]),
        expected_event_rows=data["expected_event_rows"],
    )

    assert res["status"] in ("PASS", "WARN")
    ev_summary = res["summary"]["delivery_events"]
    assert ev_summary["input"] == expected["input"] == 24
    assert ev_summary["accepted"] == expected["accepted"] == 24
    assert ev_summary["rejected"] == expected["rejected"] == 0
    assert ev_summary["duplicate"] == expected["duplicate"] == 0


def test_mixed_fixture():
    data = _load_fixture("mixed.json")
    expected = _load_fixture("expected.json")["mixed"]

    res = validate_dataset(
        {"orders": data["orders"]},
        {},
        {"events": data["events"]},
        reference_time=parse_timestamp(data["reference_time"]),
        expected_event_rows=data["expected_event_rows"],
    )

    ev_summary = res["summary"]["delivery_events"]
    assert ev_summary["input"] == expected["input"] == 30
    assert ev_summary["accepted"] == expected["accepted"] == 23
    assert ev_summary["rejected"] == expected["rejected"] == 6
    assert ev_summary["duplicate"] == expected["duplicate"] == 1
    assert (
        ev_summary["accepted"] + ev_summary["rejected"] + ev_summary["duplicate"]
        == ev_summary["input"]
    )


def test_incomplete_fixture_is_blocked():
    data = _load_fixture("incomplete.json")
    expected = _load_fixture("expected.json")["incomplete"]

    res = validate_dataset(
        {"orders": data["orders"]},
        {},
        {"events": data["events"]},
        reference_time=parse_timestamp(data["reference_time"]),
        expected_event_rows=data["expected_event_rows"],
    )

    assert res["status"] == expected["batch_status"] == "BLOCKED"
    assert res["summary"]["delivery_events"]["input"] == expected["input"] == 23


def test_mixed_order_independence():
    data = _load_fixture("mixed.json")
    baseline = validate_dataset(
        {"orders": data["orders"]},
        {},
        {"events": data["events"]},
        reference_time=parse_timestamp(data["reference_time"]),
    )
    baseline_ids = {e["event_id"] for e in baseline["accepted_events"]}

    shuffled_events = list(data["events"])
    rng = random.Random(42)
    rng.shuffle(shuffled_events)

    shuffled_res = validate_dataset(
        {"orders": data["orders"]},
        {},
        {"events": shuffled_events},
        reference_time=parse_timestamp(data["reference_time"]),
    )
    shuffled_ids = {e["event_id"] for e in shuffled_res["accepted_events"]}

    assert shuffled_res["summary"]["delivery_events"] == baseline["summary"]["delivery_events"]
    assert shuffled_ids == baseline_ids


def test_parent_rejected_reason_for_child():
    bad_order = {
        "order_id": "S06-O999",
        "customer_id": "C1",
        "merchant_id": "M1",
        "created_at": "2026-09-01T10:00:00Z",
        "order_status": "invalid_status",
        "currency": "UAH",
        "subtotal_amount": "100.00",
        "delivery_fee": "0.00",
        "discount_amount": "0.00",
        "total_amount": "100.00",
    }
    child_event = {
        "event_id": "E1",
        "delivery_id": "D1",
        "order_id": "S06-O999",
        "event_type": "order_created",
        "occurred_at": "2026-09-01T10:00:00Z",
        "available_at": "2026-09-01T10:05:00Z",
        "payload_version": 1,
    }
    res = validate_dataset({"orders": [bad_order]}, {}, {"events": [child_event]})
    assert res["status"] == "BLOCKED"
    ev_dec = [d for d in res["row_decisions"] if d["source_name"] == "events"][0]
    assert ev_dec["decision"] == "rejected"
    assert "PARENT_REJECTED" in ev_dec["reason_codes"]


def test_warn_q09_and_q10_do_not_reject():
    order = {
        "order_id": "S06-O1",
        "customer_id": "C1",
        "merchant_id": "M1",
        "created_at": "2026-09-01T10:00:00Z",
        "order_status": "delivered",
        "currency": "UAH",
        "subtotal_amount": "100.00",
        "delivery_fee": "20.00",
        "discount_amount": "0.00",
        "total_amount": "150.00",
    }
    event = {
        "event_id": "E1",
        "delivery_id": "D1",
        "order_id": "S06-O1",
        "event_type": "order_created",
        "occurred_at": "2026-09-01T10:00:00Z",
        "available_at": "2026-09-01T10:05:00Z",
        "payload_version": 1,
    }
    ref_time = datetime(2026, 9, 20, 0, 0, tzinfo=timezone.utc)
    res = validate_dataset({"orders": [order]}, {}, {"events": [event]}, reference_time=ref_time)
    assert res["status"] == "WARN"
    assert res["summary"]["orders"]["accepted"] == 1
    assert res["summary"]["delivery_events"]["accepted"] == 1
    assert res["rule_results"]["Q09"]["failed_count"] == 1
    assert res["rule_results"]["Q10"]["failed_count"] == 1
