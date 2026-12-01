"""Read bounded binary lines and aggregate records in a single pass."""

import errno
import os
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from log_analyzer.models import Analysis, Filters
from log_analyzer.parser import parse_line

MAX_LINE_BYTES = 65_536
DEFAULT_FILTERS = Filters()


def iter_logical_lines(stream: BinaryIO) -> Iterator[bytes | None]:
    """Yield payloads or one None per oversized line, draining bounded chunks.

    The byte limit excludes LF or CRLF. A final unterminated line counts once.
    Input buffers stay bounded even when an oversized line has no newline.
    """
    while chunk := stream.readline(MAX_LINE_BYTES + 2):
        if chunk.endswith(b"\n"):
            payload = chunk[:-1]
            if payload.endswith(b"\r"):
                payload = payload[:-1]
            yield payload if len(payload) <= MAX_LINE_BYTES else None
        elif len(chunk) > MAX_LINE_BYTES:
            while chunk and not chunk.endswith(b"\n"):
                chunk = stream.readline(MAX_LINE_BYTES + 2)
            yield None
        else:
            yield chunk


def analyze_stream(stream: BinaryIO, filters: Filters = DEFAULT_FILTERS) -> Analysis:
    """Count every input line and aggregate only valid records matching filters."""
    result = Analysis()
    for payload in iter_logical_lines(stream):
        result.total_lines += 1
        record = None
        if payload is not None:
            try:
                record = parse_line(payload.decode("utf-8"))
            except UnicodeDecodeError:
                pass
        if record is None:
            result.malformed_records += 1
            continue
        result.valid_records += 1
        if filters.level is not None and record.level != filters.level:
            continue
        if filters.since is not None and record.timestamp < filters.since:
            continue
        if filters.until is not None and record.timestamp >= filters.until:
            continue
        result.matched_records += 1
        result.level_counts[record.level] += 1
        if result.earliest is None or record.timestamp < result.earliest:
            result.earliest = record.timestamp
        if result.latest is None or record.timestamp > result.latest:
            result.latest = record.timestamp
        if record.level in ("ERROR", "CRITICAL"):
            result.error_messages[record.message] += 1
    return result


def _checked_stat(path: Path) -> os.stat_result:
    """Reject symbolic links in the supplied path before opening its leaf."""
    absolute = path.absolute()
    for component in (*reversed(absolute.parents), absolute):
        metadata = component.lstat()
        if stat.S_ISLNK(metadata.st_mode):
            raise OSError(errno.ELOOP, "symbolic links are not supported", str(path))
    if not stat.S_ISREG(metadata.st_mode):
        raise OSError(errno.EINVAL, "input must be a regular file", str(path))
    return metadata


def analyze_file(path: Path, filters: Filters = DEFAULT_FILTERS) -> Analysis:
    """Open a regular input read-only, with best-effort protection against races.

    Ancestor replacement and concurrent file writes remain possible. The opened
    descriptor is checked before reading, and this function never writes logs.
    """
    before = _checked_stat(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags)
    try:
        after = os.fstat(descriptor)
        if not stat.S_ISREG(after.st_mode):
            raise OSError(errno.EINVAL, "input must be a regular file", str(path))
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
            raise OSError(
                errno.EAGAIN, "input changed while opening; try again", str(path)
            )
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            return analyze_stream(stream, filters)
    finally:
        os.close(descriptor)
