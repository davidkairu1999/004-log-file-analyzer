# Learning guide

This guide is a plan for personal practice, not evidence that the practice has happened. Documentation review, personal code walkthrough and independently implemented change are all **pending**.

Use only invented records in temporary directories or the ignored `.qa/` folder. Do not use system, school, browser, authentication or personal application logs for exercises.

## 1. Trace one record

Start with:

```text
2026-12-01T08:00:00-05:00 ERROR Request failed
```

Find the function that recognizes the record, the timestamp normalization step, the filter check, the Counter increment and the reporting code. Explain each boundary aloud before changing anything.

Prediction: what UTC timestamp should appear in the result? What changes if the filter is `--level INFO`? Which whole-file counters should remain the same?

## 2. Regular expressions and capture groups

Read the record expression and identify its anchors, literal separators and capture groups. Explain why named groups help a reader understand which captured string belongs to which field.

Predict whether each line parses, then check with a focused test or the CLI:

```text
2026-12-01T13:00:00Z INFO Ready
2026-12-01 13:00:00Z INFO Ready
2026-12-01T13:00:00Z info Ready
2026-12-01T13:00:00Z INFO
2026-12-01T13:00:00Z INFO  Ready
```

Discuss the difference between the required separator and additional spaces that belong to the message. Why should an analyzer promising exact message equality avoid stripping all whitespace from messages?

## 3. Parsing versus validation

A regular expression can recognize the shape of a timestamp without proving that it names a real instant. Predict outcomes for February 30, a valid leap day, `+01:60`, omitted seconds and seven fractional digits.

Explain why calendar validation belongs after grammar recognition. Inspect how parser failure is represented and why a malformed line can be skipped while an invalid `--since` argument must stop the command.

Debugging exercise: consider a parser that passes `+01:60` directly to a permissive date-time library. What silent normalization could occur, and which test should expose it?

## 4. Iterators, generators and logical lines

Follow one call to the bounded-line generator. Explain what it retains between yields and how the consumer asks for the next line.

Prediction: how many lines and malformed records should each input have?

- An empty file.
- A single LF byte.
- One valid record without a final newline.
- A 65,537-byte line followed by a valid record.
- One invalid UTF-8 line followed by a valid record.

Why does binary mode make the line-size rule and invalid-encoding recovery easier to define? Explain why a huge line must be drained rather than split into many malformed records. Locate the test that prevents unbounded reads.

Debugging exercise: imagine removing the drain loop. Predict the incorrect line count before running an isolated test on a disposable copy of the function.

## 5. Dictionaries and Counter

Use four synthetic error records with messages `Alpha`, `Beta`, `Beta` and `Alpha`. Predict the top-two order. Add `Alpha ` with a trailing space and explain why it creates a separate key.

Compare an ordinary dictionary increment with `Counter`. Explain which counts are fixed-size severity categories and which grow with input diversity. Why does `--top 5` not restrict memory to five messages?

## 6. Timestamp normalization and boundaries

Show that `2026-12-01T13:00:00Z`, `2026-12-01T08:00:00-05:00` and `2026-12-01T14:00:00+01:00` identify the same instant.

For a range starting at `13:00:00Z` and ending at `14:00:00Z`, predict whether records exactly at either boundary match. Explain how an exclusive end allows adjacent windows to avoid counting a boundary record twice.

Debugging exercise: replace normalized datetime comparison with raw-string comparison in a disposable experiment. Construct two different offsets that demonstrate the mistake. Do not keep that change in the application.

## 7. Single-pass statistics and error rates

Create a synthetic file with one malformed line, one `INFO`, two `ERROR` and one `CRITICAL` record. Predict all file totals and the unfiltered error rate. Then predict results for `--level ERROR` and for a time window containing no valid records.

Explain why malformed lines are excluded from the denominator and why filters must affect both numerator and denominator. Explain why an all-error filtered result can have a 100% error rate even when the whole file contains successful operations.

Reorder the file and verify that earliest/latest timestamps and top-message ordering remain unchanged. Which statistics depend on arrival order, and which should not?

## 8. Memory efficiency

Distinguish a streaming input algorithm from an algorithm with constant total memory. Name what remains bounded and what can grow.

Consider a million repeated copies of one error message versus a million distinct messages. Which consumes more aggregation memory, and why? Discuss the trade-offs of approximate counting, a disk-backed database or a maximum-distinct-message limit. None of those extensions is implemented in this MVP.

## 9. JSON and safe presentation

Read text and JSON reports generated from the same synthetic file. Map each displayed percentage and count back to the JSON field. Explain the difference between JSON `null` and an empty string for a missing timestamp.

Add an invented message containing an ESC character in a test fixture. Confirm that the terminal report does not send an active escape sequence. Explain why sanitizing a displayed string should not change the stored message used for exact aggregation. JSON escapes are an encoding; decoding should recover the original string.

## 10. Observability and interpretation

A log is an event record. This tool derives summaries from events, but it does not establish why a failure happened. Discuss when error frequency, severity distribution and time bounds are useful, and what context they omit.

Consider how inconsistent severity choices or changing message text affect aggregate results. Why might a dynamic request identifier fragment exact-message counts? Describe the privacy risk of copying log messages into reports, even when the analyzer itself never sends a network request.

## Personal walkthrough checklist

Keep these pending until actually performed:

- [ ] Read README, architecture and verification evidence; explain any unclear assumption.
- [ ] Trace a valid record, an invalid record and a filtered-out record through the code.
- [ ] Explain bounded line draining, UTC normalization and the error-rate denominator.
- [ ] Run the documented checks and interpret the actual results.
- [ ] Explain the remaining memory and filesystem limitations.
- [ ] Implement and test the independent challenge yourself.

## Reserved independent challenge: `--group-by-hour`

This option is not implemented in the initial release. Add it independently after the personal walkthrough.

Acceptance criteria:

1. Group matched valid records into UTC hourly buckets, ordered chronologically.
2. Include counts for all supported severities within every returned bucket.
3. Preserve severity and time filters, including inclusive start and exclusive end.
4. Preserve existing output and behavior when the option is omitted.
5. Support both text and JSON reports with a documented schema.
6. Return a useful empty result when no records match.
7. Add focused tests for hour boundaries, offset normalization, filtering, ordering and empty input.

Before coding, predict how `13:59:59.999999Z` and `14:00:00Z` should be grouped. Decide and document whether hours with no matching records appear. Keep the first change small enough to explain without reading a generated solution.

Completion evidence should include your design explanation, your own code change, focused tests, the full quality-check results and a personal walkthrough. Merely reading this acceptance list does not satisfy the independent-change requirement.

## Technical interview questions

1. What can a regular expression validate, and what should a calendar-aware type validate?
2. Why compare timezone-aware UTC datetimes instead of ISO timestamp strings?
3. How can a generator process a huge file without loading it all at once?
4. Why can a line-by-line reader still use excessive memory without a size limit?
5. What does `Counter` simplify, and what memory trade-off does exact aggregation introduce?
6. How do you make top-N ties reproducible?
7. Why must filter semantics be shared by every matched statistic?
8. What is the difference between malformed input content and an I/O failure?
9. How do LF, CRLF, an unterminated final line and invalid UTF-8 affect counting?
10. Why are pre-open file checks insufficient to eliminate filesystem races?
11. How would you test read-only behavior without real private logs?
12. What does branch coverage reveal that statement coverage can miss?
13. Why should JSON stdout remain free of diagnostics?
14. How would you explain an all-error filter's 100% rate without implying every event in the original file failed?
15. Which extensions would you decline to preserve a focused one-day project, and why?
