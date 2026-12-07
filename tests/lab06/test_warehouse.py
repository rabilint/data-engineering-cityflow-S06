"""Unit tests for Lab 06 DWH helper functions and SCD boundary logic."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from pipeline.warehouse import normalize_city, parse_bool, parse_ts, to_kyiv_date


def test_parse_ts_utc_and_offset():
    dt_z = parse_ts("2026-09-23T20:00:00Z")
    assert dt_z == datetime(2026, 9, 23, 20, 0, 0, tzinfo=timezone.utc)

    dt_off = parse_ts("2026-09-23T23:00:00+03:00")
    assert dt_off == dt_z

    with pytest.raises(ValueError):
        parse_ts("2026-09-23T20:00:00")


def test_parse_bool():
    assert parse_bool("True") is True
    assert parse_bool("false") is False
    assert parse_bool("1") is True
    assert parse_bool("0") is False
    with pytest.raises(ValueError):
        parse_bool("maybe")


def test_normalize_city_preserves_null():
    assert normalize_city(None) is None
    assert normalize_city("") is None
    assert normalize_city("   ") is None
    assert normalize_city(" Kyiv ") == "Kyiv"


def test_to_kyiv_date_boundary():
    # 2025-09-01 21:30:00Z is 2025-09-02 00:30:00+03:00 in Europe/Kyiv
    dt = datetime(2025, 9, 1, 21, 30, 0, tzinfo=timezone.utc)
    assert to_kyiv_date(dt) == datetime(2025, 9, 2, tzinfo=ZoneInfo("Europe/Kyiv")).date()


def test_half_open_scd_interval_semantics():
    # [valid_from, valid_to)
    valid_from_old = datetime.min.replace(tzinfo=timezone.utc)
    split_ts = datetime(2026, 9, 23, 20, 0, 0, tzinfo=timezone.utc)
    t_before = datetime(2026, 9, 23, 19, 59, 59, 999999, tzinfo=timezone.utc)
    t_exact = split_ts
    t_after = datetime(2026, 9, 24, 20, 0, 0, tzinfo=timezone.utc)

    def matches(ts, vf, vt):
        return ts >= vf and (vt is None or ts < vt)

    assert matches(t_before, valid_from_old, split_ts) is True
    assert matches(t_exact, valid_from_old, split_ts) is False
    assert matches(t_exact, split_ts, None) is True
    assert matches(t_after, split_ts, None) is True
