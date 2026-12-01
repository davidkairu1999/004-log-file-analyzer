"""Aggregation and bounded, read-only file processing."""

import io
import os
import stat

import pytest

from log_analyzer import analyzer
from log_analyzer.analyzer import (
    MAX_LINE_BYTES,
    analyze_file,
    analyze_stream,
    iter_logical_lines,
)
from log_analyzer.models import LEVELS, Filters
from log_analyzer.parser import parse_timestamp

SYNTHETIC = (
    b"2026-12-01T12:00:00Z INFO Started\n"
    b"2026-12-01T12:01:00Z ERROR Zebra\n"
    b"2026-12-01T14:01:00+02:00 CRITICAL Alpha\n"
    b"2026-12-01T12:02:00Z ERROR Zebra\n"
    b"2026-12-01T12:03:00Z WARNING Slow\n"
    b"2026-12-01T12:04:00Z DEBUG Trace\n"
    b"broken\n"
    b"\n"
)


def test_file_totals_and_matched_statistics_have_distinct_scopes():
    result = analyze_stream(io.BytesIO(SYNTHETIC))
    assert (result.total_lines, result.valid_records, result.malformed_records) == (
        8,
        6,
        2,
    )
    assert result.matched_records == 6
    assert result.level_counts == dict(DEBUG=1, INFO=1, WARNING=1, ERROR=2, CRITICAL=1)
    assert result.error_count == 3
    assert result.error_rate == 0.5
    assert result.earliest == parse_timestamp("2026-12-01T12:00:00Z")
    assert result.latest == parse_timestamp("2026-12-01T12:04:00Z")
    assert result.top_errors(5) == [("Zebra", 2), ("Alpha", 1)]


def test_combined_filters_use_inclusive_start_exclusive_end():
    filters = Filters(
        level="ERROR",
        since=parse_timestamp("2026-12-01T14:01:00+02:00"),
        until=parse_timestamp("2026-12-01T07:02:00-05:00"),
    )
    result = analyze_stream(io.BytesIO(SYNTHETIC), filters)
    assert (result.total_lines, result.valid_records, result.malformed_records) == (
        8,
        6,
        2,
    )
    assert result.matched_records == result.error_count == 1
    assert result.error_rate == 1.0
    assert result.level_counts == dict(DEBUG=0, INFO=0, WARNING=0, ERROR=1, CRITICAL=0)
    assert result.earliest == result.latest == filters.since
    assert result.top_errors(5) == [("Zebra", 1)]


def test_timestamp_extrema_do_not_assume_input_is_chronological():
    payload = (
        b"2026-12-01T12:05:00Z INFO Later\n"
        b"2026-12-01T12:00:00Z ERROR Earlier\n"
        b"2026-12-01T12:03:00Z INFO Middle\n"
    )
    result = analyze_stream(io.BytesIO(payload))
    assert result.earliest == parse_timestamp("2026-12-01T12:00:00Z")
    assert result.latest == parse_timestamp("2026-12-01T12:05:00Z")


def test_zero_matches_and_empty_file_have_useful_empty_statistics():
    for result in (
        analyze_stream(io.BytesIO()),
        analyze_stream(
            io.BytesIO(SYNTHETIC),
            Filters(since=parse_timestamp("2027-01-01T00:00:00Z")),
        ),
    ):
        assert result.matched_records == result.error_count == 0
        assert result.error_rate == 0.0
        assert result.earliest is None and result.latest is None
        assert result.level_counts == dict.fromkeys(LEVELS, 0)
        assert result.top_errors(5) == []


def test_error_messages_use_exact_equality_and_lexicographic_ties():
    payload = b"".join(
        f"2026-12-01T12:00:00Z ERROR {message}\n".encode()
        for message in ["Zebra", "Alpha", "Zebra", "Alpha", "Alpha ", "Beta"]
    )
    result = analyze_stream(io.BytesIO(payload))
    assert result.top_errors(3) == [("Alpha", 2), ("Zebra", 2), ("Alpha ", 1)]
    assert result.error_messages["Alpha "] == 1


def test_top_error_limit_is_validated_for_direct_library_callers():
    result = analyze_stream(io.BytesIO(SYNTHETIC))
    for invalid in (0, -1, 101, True, 1.5):
        with pytest.raises(ValueError):
            result.top_errors(invalid)
    assert result.top_errors(1) == [("Zebra", 2)]
    assert result.top_errors(100) == [("Zebra", 2), ("Alpha", 1)]


@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b""])
def test_byte_limit_boundaries(ending):
    for size in [MAX_LINE_BYTES - 1, MAX_LINE_BYTES, MAX_LINE_BYTES + 1]:
        payload = b"x" * size
        expected = payload if size <= MAX_LINE_BYTES else None
        assert list(iter_logical_lines(io.BytesIO(payload + ending))) == [expected]


def test_oversized_logical_lines_are_drained_and_counted_once():
    payload = (
        b"x" * (MAX_LINE_BYTES * 4 + 7)
        + b"\n"
        + b"2026-12-01T12:00:00Z INFO Survived\n"
        + b"z" * (MAX_LINE_BYTES * 2)
    )
    result = analyze_stream(io.BytesIO(payload))
    assert result.total_lines == 3
    assert result.valid_records == result.matched_records == 1
    assert result.malformed_records == 2


def test_line_cap_applies_to_bytes_and_accepts_a_record_at_the_limit():
    prefix = b"2026-12-01T12:00:00Z INFO "
    maximum = prefix + b"x" * (MAX_LINE_BYTES - len(prefix))
    utf8_oversized = prefix + "\u00e9".encode() * (MAX_LINE_BYTES // 2)
    result = analyze_stream(io.BytesIO(maximum + b"\n" + utf8_oversized + b"\n"))
    assert result.total_lines == 2
    assert result.valid_records == result.matched_records == 1
    assert result.malformed_records == 1


def test_invalid_utf8_blank_crlf_and_unterminated_final_record():
    payload = (
        b"\xff\n\r\n2026-12-01T12:00:00Z INFO First\r\n2026-12-01T12:00:01Z ERROR Last"
    )
    result = analyze_stream(io.BytesIO(payload))
    assert (result.total_lines, result.valid_records, result.malformed_records) == (
        4,
        2,
        2,
    )
    assert result.error_count == 1
    assert result.top_errors(5) == [("Last", 1)]


class BoundedStream:
    """Guard against reading an entire synthetic input in one operation."""

    def __init__(self, source):
        self.source = source
        self.calls = 0

    def readline(self, size=-1):
        assert 0 < size <= MAX_LINE_BYTES + 2
        self.calls += 1
        return self.source.readline(size)

    def read(self, *args):
        raise AssertionError("Unbounded input read is forbidden")

    def readlines(self, *args):
        raise AssertionError("Reading all lines is forbidden")


def test_large_synthetic_file_is_processed_incrementally(tmp_path):
    path = tmp_path / "synthetic.log"
    count = 50_000
    with path.open("wb") as output:
        for _ in range(count):
            output.write(b"2026-12-01T12:00:00Z ERROR Repeated synthetic error\n")
    with path.open("rb") as source:
        guarded = BoundedStream(source)
        result = analyze_stream(guarded)
    assert guarded.calls > count
    assert result.total_lines == result.matched_records == count
    assert result.top_errors(5) == [("Repeated synthetic error", count)]


def test_source_contents_and_modification_time_are_preserved(tmp_path):
    path = tmp_path / "synthetic.log"
    path.write_bytes(SYNTHETIC)
    os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    before = path.stat()
    result = analyze_file(path)
    assert result.valid_records == 6
    assert path.read_bytes() == SYNTHETIC
    assert path.stat().st_mtime_ns == before.st_mtime_ns


def test_missing_directory_and_symlink_inputs_are_rejected(tmp_path):
    target = tmp_path / "synthetic.log"
    target.write_bytes(SYNTHETIC)
    link = tmp_path / "link.log"
    link.symlink_to(target)
    for path in (tmp_path / "missing.log", tmp_path, link):
        with pytest.raises(OSError):
            analyze_file(path)


def test_symlink_in_parent_directory_is_rejected(tmp_path):
    directory = tmp_path / "real"
    directory.mkdir()
    (directory / "synthetic.log").write_bytes(SYNTHETIC)
    link = tmp_path / "linked"
    link.symlink_to(directory, target_is_directory=True)
    with pytest.raises(OSError):
        analyze_file(link / "synthetic.log")


@pytest.mark.parametrize("change", ["identity", "file_type"])
def test_opened_file_is_rechecked_and_descriptor_closed(tmp_path, monkeypatch, change):
    path = tmp_path / "synthetic.log"
    path.write_bytes(SYNTHETIC)
    real_open = os.open
    real_fstat = os.fstat
    opened = []

    def capture_open(*args, **kwargs):
        descriptor = real_open(*args, **kwargs)
        opened.append(descriptor)
        return descriptor

    def changed_metadata(descriptor):
        fields = list(real_fstat(descriptor))
        if change == "identity":
            fields[1] += 1
        else:
            fields[0] = stat.S_IFIFO | 0o600
        return os.stat_result(fields)

    monkeypatch.setattr(analyzer.os, "open", capture_open)
    monkeypatch.setattr(analyzer.os, "fstat", changed_metadata)
    with pytest.raises(OSError):
        analyze_file(path)
    assert len(opened) == 1
    with pytest.raises(OSError):
        real_fstat(opened[0])


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO requires POSIX")
def test_fifo_is_rejected_without_opening_it(tmp_path):
    path = tmp_path / "synthetic.fifo"
    os.mkfifo(path)
    with pytest.raises(OSError):
        analyze_file(path)


def test_file_open_failure_is_propagated(tmp_path, monkeypatch):
    path = tmp_path / "synthetic.log"
    path.write_bytes(SYNTHETIC)

    def fail(*args, **kwargs):
        raise PermissionError("Synthetic permission failure")

    monkeypatch.setattr(analyzer.os, "open", fail)
    with pytest.raises(PermissionError, match="Synthetic permission failure"):
        analyze_file(path)


def test_midstream_io_failure_does_not_return_partial_success():
    class FailingStream:
        calls = 0

        def readline(self, size):
            self.calls += 1
            if self.calls == 1:
                return b"2026-12-01T12:00:00Z INFO Before failure\n"
            raise OSError("Synthetic read failure")

    with pytest.raises(OSError, match="Synthetic read failure"):
        analyze_stream(FailingStream())
