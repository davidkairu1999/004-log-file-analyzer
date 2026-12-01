# Verification — 2026-12-01

Local verification used Python 3.12.2 on macOS arm64, inside project-local virtual environments. All input fixtures were synthetic. No private, system, school, authentication or browser logs were inspected.

| Check | Actual result |
| --- | --- |
| `ruff check .` | PASS |
| `ruff format --check .` | PASS |
| `pytest --cov=log_analyzer --cov-branch --cov-report=term-missing --cov-report=json` | 84 passed, zero skipped |
| Statement coverage | 222 / 230 = 96.52% |
| Branch coverage | 60 / 60 = 100.00% |
| Combined coverage | 282 / 290 = 97.24% |
| `python -m pip check` | No broken requirements |
| `python -m build --no-isolation` | Source distribution and wheel built successfully |
| Clean installed wheel | Both console and module entry points passed outside the source directory |
| Runtime package metadata | No third-party dependencies |
| `pip-audit -r requirements-dev.txt --no-deps --disable-pip` | No known vulnerabilities found in the pinned dependency set |

Coverage includes both statements and branches, with no source exclusions. The eight uncovered statements are the module entry point and closed-pipe cleanup, which are exercised in subprocess tests but are not measured by the in-process coverage run. Both entry points also pass clean-wheel verification. This is not a claim of exhaustive correctness. The dependency audit is a dated advisory snapshot, not a guarantee about future disclosures. Package versions were checked against PyPI metadata; the audit uses the Python Packaging Advisory Database through PyPI.

## Behavior exercised

Tests cover all severity levels, strict timestamp shape and calendar validation, invalid offsets, UTC overflow, timezone normalization, malformed/blank/invalid-UTF-8 records, exact byte boundaries with LF/CRLF/EOF, oversized draining, missing final newline, and a 50,000-line generated stream that forbids unbounded reads. They also cover filtered denominators, combined filters, half-open boundaries, out-of-order timestamps, exact messages, deterministic ties, top limits, empty results, JSON/text consistency, terminal controls and output encoding/write/flush failures and a real subprocess closed pipe.

File tests cover missing files, directories, symlinks including parent components, FIFO rejection, simulated open/read failures, raced inode/type changes, descriptor closure, and preserved input bytes and modification time. Access time is not promised unchanged. CLI tests cover argument errors, status codes, installed console invocation and module execution.

## Reproduce the clean-wheel demonstration

Run from the repository with its development environment activated:

```sh
python -m build --no-isolation
python -m venv .venv-wheel
.venv-wheel/bin/python -m pip install --no-deps dist/*.whl
mkdir -p .qa/wheel-check
cd .qa/wheel-check
../../.venv-wheel/bin/python ../../scripts/verify_installed.py
```

The verification script creates and removes its own synthetic fixture. It checks every command's exit status and stderr, parses JSON, verifies filter results, and compares the input SHA-256 and nanosecond modification time after each command. Its fixture has 13 logical lines: 9 valid and 4 malformed, including bad text, a blank line, invalid UTF-8 and an oversized line. The last record has no trailing newline. Five matched ERROR/CRITICAL records yield `5 / 9`, displayed as 55.56%. The filtered interval matches one ERROR and excludes its end boundary.

[Actual transcript](demo.txt) · [Image rendered from the actual transcript](demo.png)

The transcript normalizes its temporary input path to `.qa/server.log`. The image is a presentation of captured command output, not an invented browser application or a claim of a hosted CLI demo.

## Publication evidence

The public repository owner and visibility were verified through GitHub's API. Exact published commits, matching Actions results, portfolio deployment and index synchronization are recorded in [the project report](project-report.md) after verification. Local checks alone do not establish remote CI success.
