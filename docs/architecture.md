# Architecture

The analyzer uses a single pipeline: explicitly selected file → bounded binary lines → validated records → filtered aggregation → one report. The separation keeps parsing and calculations testable without a command-line process or real user logs.

## Responsibilities

| Module | Responsibility |
| --- | --- |
| `cli.py` | Parse and validate options, call analysis, render output, map failures to exit codes |
| `parser.py` | Recognize the documented grammar, validate timestamps, create UTC records |
| `models.py` | Dataclasses for records, filters and analysis results; derived statistics |
| `analyzer.py` | Open a safe input file, iterate bounded lines, aggregate matching records |
| `reporting.py` | Build one report structure and render text or JSON safely |
| `__main__.py` | Delegate `python -m log_analyzer` to the CLI |

## Regular-expression parsing and validation

A regular expression anchors the entire record and captures timestamp, severity and message. Explicit ASCII digit ranges and separators keep the accepted language narrow. Named groups make the fields easier to follow than positional group numbers.

A grammar match is necessary but insufficient. A string shaped like February 30 still has an invalid date. `datetime` performs calendar validation after the timestamp expression constrains the format. Offset hour/minute bounds are checked by the grammar before conversion; relying only on a permissive parser could normalize an invalid offset. The supported fraction is one to six decimal digits, matching microsecond precision without silently truncating additional input.

Every timestamp must include `Z` or a numeric offset. Normalization produces an aware UTC `datetime`, allowing equivalent instants with different offsets to compare correctly. UTC conversion overflow at the calendar's extremes is treated as invalid input. A parsed record is immutable data with a timestamp, severity and exact message.

The parser returns no record for malformed lines. It does not log the rejected content or terminate the remaining analysis. Argument timestamps use the same rules, but a malformed argument is a command-line error because it changes the meaning of the entire request.

## Bounded streaming

The file is opened in binary mode so the size limit applies to bytes and invalid UTF-8 affects only its own logical line. The iterator requests bounded chunks with `readline(size)`. It never calls an unbounded `read()` or `readlines()`.

A line may contain at most 65,536 payload bytes. LF or CRLF is removed before checking payload size. If a line is oversized, the iterator drains the rest through its terminating LF or EOF using bounded chunks. It yields one malformed marker for that entire logical line. A final nonempty unterminated line is yielded once; an empty file yields nothing. A bare CR is not a line separator.

Only bounded lines are decoded with strict UTF-8. A decode failure increments the malformed count once. Blank lines and records failing grammar or timestamp validation take the same malformed path. Input error recovery concerns malformed **content**; an actual operating-system reading failure aborts the operation with a nonzero exit and no partial success report.

## Single-pass aggregation

Each yielded logical line increments the total count. Successfully parsed records increment the valid count before filters are applied. Records satisfying all filters increment the matched count and the appropriate severity count. Unmatched valid records remain part of the file totals.

Severity filtering uses exact equality. Start time is inclusive and end time exclusive. A valid bounded range requires `since < until`. The filter model normalizes aware timestamps to UTC. Since input need not be sorted, earliest/latest timestamps are maintained using minimum and maximum comparisons rather than first/last positions.

A `Counter` stores matched `ERROR` and `CRITICAL` messages together. Message keys retain exact case and whitespace. Frequent errors sort by `(-count, message)` before taking the requested number, making ties deterministic. Selecting only `ERROR`, for example, excludes `CRITICAL` records from every matched statistic.

The combined error count is `ERROR + CRITICAL`. Error rate divides that count by matched valid records, not all file lines and not all parsed records. When no records match, the rate is `0.0` and timestamp bounds remain absent.

## Reporting and terminal safety

Both formats start from the same result fields. JSON has separate `file`, `filters` and `matched` objects so consumers can distinguish pre-filter totals from post-filter measurements. Missing timestamp bounds are `null`; the rate remains a numeric fraction. Text converts that fraction to a percentage and uses readable empty states.

Messages may contain terminal escape sequences or invisible formatting characters even when they are valid UTF-8. Text rendering and diagnostics escape unsafe characters instead of executing or displaying their control effects. JSON serialization escapes them while preserving the original string after decoding. Escaping happens at the presentation boundary; it does not alter Counter keys or tie ordering.

Rendering occurs only after successful analysis, so a reading failure produces no report. Output can itself fail after some bytes have been written, for example because the destination closes or cannot encode the output. The CLI checks output and flushing errors and returns status 1; consumers must check the exit status before accepting a report. The tool writes neither reports nor log contents to another path automatically.

## File safety and remaining races

File-type checks inspect the supplied path and its parent components, rejecting symlinks and nonregular input files before opening. The input is opened read-only; no create, truncate or write mode is used. Where supported, `O_NOFOLLOW` prevents following a final-component symlink and `O_NONBLOCK` prevents a raced FIFO from blocking the open. A descriptor check verifies regular-file type, and device/inode comparison checks that the opened file matches the inspected file.

These defenses reduce common races; they are not a complete security boundary against a hostile process controlling the path. Parent directories can change between checks, hard links can name the same inode, and another process may modify the file while it is read. Platform flag availability differs. There is no lock or snapshot guarantee, and access time may be updated by the filesystem. Prefer stable files in directories you control.

Shell redirection is outside this boundary. Redirecting output onto the input may truncate the file before this application opens it. Use a distinct output path.

## Complexity and trade-offs

Let `B` be total input bytes, `L` the fixed line limit, `U` the number of distinct matched error/critical messages, and `M` the bytes needed to retain those messages.

- Parsing and aggregation make one pass through input, requiring O(B) work, apart from message-hash/string comparison costs.
- Exact top-message sorting requires O(U log U) comparisons, which can inspect message text for ties.
- Bounded input buffering uses O(L) memory. Aggregation adds O(M + U), and sorting adds O(U) references. The bounded `--top` value limits displayed results, not the size of the exact Counter.

The design favors understandable exact results over approximate heavy-hitter algorithms or on-disk aggregation. It deliberately supports one format and finite local files. Format detection, compressed input, traceback grouping, follow mode and distributed collection would introduce new semantics outside this one-day MVP.

## Error policy

Malformed content is counted and skipped; it is an expected data-quality outcome. Invalid options exit with status 2. File opening, reading or output failures exit with status 1 and a sanitized stderr diagnostic. Output failures may leave partial output; reading failures produce no report. Successful analysis exits with status 0 even when malformed records are present. Help and version commands do not require an input file.

## Learning boundary

Implementation, tests and publication establish engineering evidence. The user's personal review and walkthrough remain pending. Hourly aggregation is reserved for the independent `--group-by-hour` challenge in the learning guide and must not be inferred from the existing timestamp range feature.
