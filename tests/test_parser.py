"""Parsing checks use invented messages and explicit timezone examples."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from log_analyzer.models import LEVELS, Filters
from log_analyzer.parser import parse_line, parse_timestamp


@pytest.mark.parametrize("level", LEVELS)
def test_every_level_preserves_message(level):
    record = parse_line(f"2026-12-01T13:00:00Z {level} Synthetic message  ")
    assert record is not None
    assert record.timestamp == datetime(2026, 12, 1, 13, tzinfo=UTC)
    assert record.level == level
    assert record.message == "Synthetic message  "


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("2026-12-01T15:30:00+02:30", datetime(2026, 12, 1, 13, tzinfo=UTC)),
        ("2026-12-01T08:00:00-05:00", datetime(2026, 12, 1, 13, tzinfo=UTC)),
        (
            "2024-02-29T23:59:59.123456Z",
            datetime(2024, 2, 29, 23, 59, 59, 123456, tzinfo=UTC),
        ),
        (
            "2026-12-01T00:00:00.1+00:00",
            datetime(2026, 12, 1, 0, 0, 0, 100000, tzinfo=UTC),
        ),
        ("2026-12-01T00:00:00+23:59", datetime(2026, 11, 30, 0, 1, tzinfo=UTC)),
    ],
)
def test_timestamp_normalization(source, expected):
    assert parse_timestamp(source) == expected
    assert parse_timestamp(source).tzinfo is UTC


@pytest.mark.parametrize(
    "source",
    [
        "2026-02-29T12:00:00Z",
        "2026-13-01T12:00:00Z",
        "2026-12-01T24:00:00Z",
        "2026-12-01T12:60:00Z",
        "2026-12-01T12:00:60Z",
        "2026-12-01T12:00:00+01:60",
        "2026-12-01T12:00:00+24:00",
        "2026-12-01T12:00:00",
        "2026-12-01T12:00Z",
        "2026-12-01 12:00:00Z",
        "2026-12-01T12:00:00z",
        "2026-12-01T12:00:00.1234567Z",
        "2026-12-01T12:00:00.Z",
        "2026-12-01T12:00:00+0100",
        "２０２６-12-01T12:00:00Z",
        "0001-01-01T00:00:00+01:00",
        "9999-12-31T23:59:59-01:00",
    ],
)
def test_invalid_timestamps_are_rejected(source):
    with pytest.raises(ValueError):
        parse_timestamp(source)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "   ",
        "not a record",
        "2026-12-01T13:00:00Z",
        "2026-12-01T13:00:00Z INFO",
        "2026-12-01T13:00:00Z INFO ",
        "2026-12-01T13:00:00Z INFO \t ",
        "2026-12-01T13:00:00Z TRACE Unsupported",
        "2026-12-01T13:00:00Z info Lowercase",
        "2026-02-29T13:00:00Z ERROR Invalid date",
    ],
)
def test_malformed_record_returns_none(line):
    assert parse_line(line) is None


def test_filters_reject_bad_levels_and_time_ranges():
    start = parse_timestamp("2026-12-01T13:00:00Z")
    earlier = parse_timestamp("2026-12-01T12:00:00Z")
    for values in (
        {"level": "TRACE"},
        {"since": start, "until": start},
        {"since": start, "until": earlier},
        {"since": datetime(2026, 12, 1)},
    ):
        with pytest.raises(ValueError):
            Filters(**values)


def test_filter_normalization_rejects_datetimes_outside_utc_calendar():
    for value in (
        datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=1))),
        datetime(9999, 12, 31, 23, 59, tzinfo=timezone(timedelta(hours=-1))),
    ):
        with pytest.raises(ValueError, match="outside the UTC date range"):
            Filters(since=value)
