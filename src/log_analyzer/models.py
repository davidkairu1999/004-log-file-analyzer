"""Small data models shared by parsing, analysis, and reporting."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


@dataclass(frozen=True)
class LogRecord:
    """A validated record with a UTC timestamp and its exact message."""

    timestamp: datetime
    level: str
    message: str


@dataclass(frozen=True)
class Filters:
    """Optional severity and inclusive-start/exclusive-end UTC boundaries."""

    level: str | None = None
    since: datetime | None = None
    until: datetime | None = None

    def __post_init__(self) -> None:
        if self.level is not None and self.level not in LEVELS:
            raise ValueError("level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        for name in ("since", "until"):
            timestamp = getattr(self, name)
            if timestamp is not None:
                if timestamp.utcoffset() is None:
                    raise ValueError(f"{name} must include an explicit timezone")
                try:
                    normalized = timestamp.astimezone(UTC)
                except (OverflowError, ValueError) as error:
                    raise ValueError(f"{name} is outside the UTC date range") from error
                object.__setattr__(self, name, normalized)
        if self.since is not None and self.until is not None:
            if self.since >= self.until:
                raise ValueError("since must be earlier than until")


@dataclass
class Analysis:
    """Whole-file totals and statistics for records matching the filters."""

    total_lines: int = 0
    valid_records: int = 0
    malformed_records: int = 0
    matched_records: int = 0
    level_counts: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(LEVELS, 0)
    )
    earliest: datetime | None = None
    latest: datetime | None = None
    error_messages: Counter[str] = field(default_factory=Counter)

    @property
    def error_count(self) -> int:
        return self.level_counts["ERROR"] + self.level_counts["CRITICAL"]

    @property
    def error_rate(self) -> float:
        return self.error_count / self.matched_records if self.matched_records else 0.0

    def top_errors(self, top: int = 5) -> list[tuple[str, int]]:
        """Return frequent messages with deterministic alphabetical tie ordering."""
        if type(top) is not int or not 1 <= top <= 100:
            raise ValueError("top must be an integer between 1 and 100")
        return sorted(
            self.error_messages.items(), key=lambda item: (-item[1], item[0])
        )[:top]
