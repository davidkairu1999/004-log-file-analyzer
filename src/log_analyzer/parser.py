"""Parse one documented log record without filesystem or output side effects."""

import re
from datetime import UTC, datetime

from log_analyzer.models import LogRecord

# Regex validates shape and offset ranges; datetime validates calendar values.
TIMESTAMP_PATTERN = (
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)
TIMESTAMP_RE = re.compile(TIMESTAMP_PATTERN)
RECORD_RE = re.compile(
    rf"(?P<timestamp>{TIMESTAMP_PATTERN}) "
    r"(?P<level>DEBUG|INFO|WARNING|ERROR|CRITICAL) (?P<message>[^\n]+)"
)


def parse_timestamp(text: str) -> datetime:
    """Accept seconds, 1–6 fractional digits, and Z or a ±00:00–23:59 offset."""
    if TIMESTAMP_RE.fullmatch(text) is None:
        raise ValueError(
            "timestamp must use YYYY-MM-DDTHH:MM:SS[.ffffff]Z "
            "or an explicit ±HH:MM offset"
        )
    try:
        return datetime.fromisoformat(text).astimezone(UTC)
    except (ValueError, OverflowError) as error:
        raise ValueError("timestamp has an invalid date, time, or UTC range") from error


def parse_line(text: str) -> LogRecord | None:
    """Parse line content without its LF/CRLF terminator; preserve the message."""
    match = RECORD_RE.fullmatch(text)
    if match is None or not match["message"].strip():
        return None
    try:
        timestamp = parse_timestamp(match["timestamp"])
    except ValueError:
        return None
    return LogRecord(timestamp, match["level"], match["message"])
