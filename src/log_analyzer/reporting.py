"""One report schema shared by human and machine-readable output."""

import json
from datetime import datetime

from log_analyzer.models import LEVELS, Analysis, Filters


def safe_text(value: str) -> str:
    """Escape characters that could manipulate terminals or visual ordering."""
    return "".join(
        character
        if character.isprintable()
        else json.dumps(character, ensure_ascii=True)[1:-1]
        for character in value
    )


def utc_text(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value else None


def report_data(result: Analysis, filters: Filters, top: int) -> dict:
    return {
        "file": {
            "total_lines": result.total_lines,
            "valid_records": result.valid_records,
            "malformed_records": result.malformed_records,
        },
        "filters": {
            "level": filters.level,
            "since": utc_text(filters.since),
            "until": utc_text(filters.until),
        },
        "matched": {
            "records": result.matched_records,
            "level_counts": result.level_counts,
            "error_count": result.error_count,
            "error_rate": result.error_rate,
            "earliest": utc_text(result.earliest),
            "latest": utc_text(result.latest),
            "top_errors": [
                {"message": message, "count": count}
                for message, count in result.top_errors(top)
            ],
        },
    }


def render_json(result: Analysis, filters: Filters, top: int) -> str:
    return json.dumps(report_data(result, filters, top), indent=2, ensure_ascii=True)


def render_text(result: Analysis, filters: Filters, top: int) -> str:
    data = report_data(result, filters, top)
    active = data["filters"]
    matched = data["matched"]
    lines = [
        "Log analysis",
        "File totals (before filters)",
        f"  Total lines: {result.total_lines}",
        f"  Valid records: {result.valid_records}",
        f"  Malformed records: {result.malformed_records}",
        "Filters (since inclusive; until exclusive)",
        f"  Level: {active['level'] or 'all'}",
        f"  Since: {active['since'] or 'unbounded'}",
        f"  Until: {active['until'] or 'unbounded'}",
        "Matched valid records",
        f"  Records: {result.matched_records}",
        *[f"  {level}: {result.level_counts[level]}" for level in LEVELS],
        f"  ERROR + CRITICAL: {result.error_count}",
        f"  Error rate: {result.error_rate:.2%}",
        f"  Earliest: {matched['earliest'] or 'none'}",
        f"  Latest: {matched['latest'] or 'none'}",
        f"Top error and critical messages (up to {top})",
    ]
    lines.extend(
        f"  {item['count']} x {safe_text(item['message'])}"
        for item in matched["top_errors"]
    )
    if not matched["top_errors"]:
        lines.append("  No matching error or critical messages.")
    return "\n".join(lines)
