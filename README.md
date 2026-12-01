# Project 004 — Log File Analyzer

A Python command-line tool that turns explicitly selected application logs into severity counts, time ranges, error rates and frequent-error summaries. Runtime uses the Python standard library only; no network services or telemetry are involved.

**Status: Implemented.** Project 004 belongs to the original Project 100 curriculum. Implementation and publication evidence is recorded in [verification](docs/verification.md) and the [project report](docs/project-report.md). Personal documentation review, code walkthrough and the independent change remain pending. This project is not **Completed**.

## Install

Use Python 3.12 and a project-local virtual environment. The examples below use a POSIX shell; on Windows activate `.venv\Scripts\activate` instead.

```sh
git clone https://github.com/davidkairu1999/004-log-file-analyzer.git
cd 004-log-file-analyzer
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip install --no-build-isolation -e .
log-analyzer --version
log-analyzer --help
```

Development and build dependencies are pinned in `requirements-dev.txt`. The installed application has no third-party runtime dependencies. To use a built wheel in a separate environment, install the `.whl` from `dist/` with that environment's `python -m pip install`.

## Try a synthetic log

Keep demonstration data in the ignored `.qa/` directory. All messages below are invented.

```sh
mkdir -p .qa
cat > .qa/server.log <<'LOG'
2026-12-01T13:00:00Z INFO Server started
2026-12-01T13:00:01Z DEBUG Cache initialized
2026-12-01T13:01:00Z WARNING Request delayed
2026-12-01T13:02:00Z ERROR Request failed
2026-12-01T13:03:00Z CRITICAL Service unavailable
2026-12-01T13:04:00Z ERROR Request failed
LOG
log-analyzer analyze .qa/server.log
log-analyzer analyze .qa/server.log --level ERROR
log-analyzer analyze .qa/server.log --since 2026-12-01T13:02:00Z --until 2026-12-01T13:04:00Z
log-analyzer analyze .qa/server.log --top 10 --format json
python -m log_analyzer analyze .qa/server.log
```

An input filename is mandatory. The tool never searches for logs. [The recorded terminal demonstration](docs/demo.txt) captures an actual run; it is separate from this reproducible example.

## Supported format

Each record has this grammar:

```text
TIMESTAMP LEVEL MESSAGE
```

The timestamp, level and message are separated by one ASCII space. The remaining message is preserved exactly, including additional leading or trailing spaces; it must contain at least one non-whitespace character. Severity is case-sensitive: `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`.

Timestamps use `YYYY-MM-DDTHH:MM:SS`, an optional decimal fraction of 1–6 digits, and a required uppercase `Z` or numeric `±HH:MM` offset. For example:

```text
2026-12-01T13:00:00Z
2026-12-01T08:00:00.125-05:00
2026-12-01T14:00:00+01:00
```

The parser requires uppercase `T` and `Z`, real calendar dates, hours 00–23, minutes and seconds 00–59, offset hours 00–23 and offset minutes 00–59. Leap seconds, timezone names, omitted seconds, missing timezones and fractions longer than six digits are unsupported. UTC normalization must also stay within Python's representable calendar years 0001–9999. All comparisons and reported timestamps use UTC.

Input must be UTF-8. LF and CRLF terminate logical lines; a final line without a newline still counts. An empty file has zero lines. Each blank, malformed, invalid-UTF-8 or oversized logical line counts once as malformed, and processing continues. The maximum payload is 65,536 bytes per line, excluding LF or CRLF. A UTF-8 byte-order mark is not part of the grammar. There is no automatic format detection, multiline traceback assembly, compressed-log support or live tailing.

## Filters and statistics

`--level` selects exactly one severity, not a minimum severity threshold. `--since` includes its boundary; `--until` excludes its boundary. Filters combine with logical AND and accept the timestamp grammar above. Equal or reversed start/end ranges are errors. `--top` accepts integers from 1 to 100 and defaults to 5.

File statistics always describe the entire input:

- Total input logical lines.
- Valid parsed records.
- Malformed records.

Matched statistics describe only valid records satisfying every active filter:

- Record count and counts for all five severity levels.
- Combined `ERROR` and `CRITICAL` count.
- Error rate: `(ERROR + CRITICAL) / matched valid records`.
- Earliest and latest matched timestamps, regardless of input order.
- Most frequent error and critical messages, combined by exact message equality.

Zero matched records produce an error rate of zero, no timestamp range and no common errors. Frequent messages sort by descending count, then lexicographically by their original message text. Matching is case-sensitive; whitespace differences remain meaningful.

## Text and JSON output

Text is the default format. It shows file totals, active filters, matched counts, a percentage error rate, UTC timestamps and common errors. `--format json` emits equivalent structured results with a numeric error-rate fraction:

| JSON location | Meaning |
| --- | --- |
| `file.total_lines`, `file.valid_records`, `file.malformed_records` | Whole-file counts |
| `filters.level`, `filters.since`, `filters.until` | Active filters; absent choices are `null` |
| `matched.records`, `matched.level_counts` | Matched count and per-level counts |
| `matched.error_count`, `matched.error_rate` | Combined errors and rate from 0 to 1 |
| `matched.earliest`, `matched.latest` | UTC timestamps, or `null` |
| `matched.top_errors` | Ordered objects containing `message` and `count` |

JSON stdout contains only the report. Diagnostics go to stderr. Unsafe terminal control characters in text messages and diagnostics are escaped. JSON escapes preserve the original value when decoded.

Exit status `0` means analysis succeeded, including files containing malformed records or no matching records. Exit status `2` indicates invalid command-line arguments. Exit status `1` indicates a file access, reading or output failure. A reading failure produces no report. An output failure can leave partial output, so consumers must check the exit status before accepting a report.

The tool writes reports to stdout only. To save one, redirect to a **different** path:

```sh
log-analyzer analyze .qa/server.log --format json > .qa/report.json
```

Never redirect onto the input file. A shell opens and may truncate the destination before the analyzer starts, so the application cannot prevent that loss.

## Read-only behavior and privacy

The application requires a readable regular file and rejects symlinks in the supplied path, including parent components, as well as directories and special files. Use the physical path if your usual directory is a symlink. It opens input read-only and never edits, renames or deletes it. Tests verify that contents and modification time remain unchanged; an operating system may still update access time.

Only analyze data you are authorized to access. Real logs can contain credentials, account identifiers and personal messages. Reports reproduce frequent error messages, so treat output as potentially sensitive too. Keep private logs and reports outside source control and review outputs before sharing them. Development, tests and demonstrations use synthetic data exclusively.

File checks and available operating-system flags reduce replacement races. They do not provide a transactional snapshot: concurrent writers, hard links and parent-directory changes remain limitations. Platform support for no-follow and nonblocking flags varies. See [architecture](docs/architecture.md) for the exact safety boundary.

## Architecture and resource use

`cli.py` handles arguments, `parser.py` validates records, `analyzer.py` streams and aggregates, `models.py` holds structured data, and `reporting.py` produces text and JSON from one result. `__main__.py` supports module execution.

Input is processed incrementally using bounded reads. Oversized lines are drained in chunks rather than accumulated. Streaming input does **not** imply constant total memory: exact error-message aggregation stores each distinct matched error/critical message in a `Counter`. Memory therefore grows with distinct message content, and the final frequency ordering also needs space proportional to distinct messages. The tool is intended for finite local files, not hostile unbounded streams or an observability service.

## Development checks

With the development environment activated:

```sh
ruff check .
ruff format --check .
pytest --cov=log_analyzer --cov-branch --cov-report=term-missing
python -m build --no-isolation
```

The test suite covers parsing, boundaries, filters, bounded input processing, malformed records, reporting, terminal safety, file safety and CLI behavior. CI also checks packaging and the installed console/module commands. [Verification](docs/verification.md) records actual commands, test counts, statement/branch coverage and clean-wheel verification. A passing local command alone is not a claim that a particular remote CI run succeeded.

## Learning and independent work

Read the [architecture guide](docs/architecture.md), then work through the [learning guide](docs/learning-guide.md). The reserved independent challenge is `--group-by-hour`: chronological UTC hourly buckets with severity counts, existing filter behavior, text/JSON output, empty states and focused tests. This option is deliberately **not implemented** in the initial release.

Documentation review, a personal code walkthrough and that independently implemented change must be verified before this project can be marked **Completed**. Publication establishes implementation evidence, not personal mastery.
