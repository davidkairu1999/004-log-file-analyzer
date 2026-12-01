"""Exercise a clean installed wheel with synthetic input outside the source tree."""

import hashlib
import importlib.metadata
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    executable = Path(sys.executable).parent / "log-analyzer"
    assert importlib.metadata.requires("project100-log-analyzer") is None
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
        log = Path(directory).resolve() / "server.log"
        log.write_bytes(
            b"2026-12-01T13:00:00Z INFO Server started\n"
            b"2026-12-01T13:00:01Z DEBUG Cache initialized\n"
            b"2026-12-01T13:01:00Z WARNING Request delayed\n"
            b"2026-12-01T13:02:00Z ERROR Request failed\n"
            b"2026-12-01T13:03:00Z CRITICAL Service unavailable\n"
            b"2026-12-01T13:04:00Z ERROR Request failed\n"
            b"2026-12-01T14:04:00+01:00 ERROR Offset boundary\n"
            b"2026-12-01T13:05:00Z INFO Request complete\n"
            b"malformed record\n\n\xff\n"
            + b"x" * 65_537
            + b"\n2026-12-01T13:06:00Z ERROR Final line"
        )
        original = hashlib.sha256(log.read_bytes()).hexdigest()
        modified = log.stat().st_mtime_ns

        def run(args: list[str], module: bool = False) -> str:
            prefix = (
                [sys.executable, "-m", "log_analyzer"] if module else [str(executable)]
            )
            result = subprocess.run(
                [*prefix, *args], capture_output=True, text=True, check=True
            )
            assert not result.stderr
            assert hashlib.sha256(log.read_bytes()).hexdigest() == original
            assert log.stat().st_mtime_ns == modified
            shown = "python -m log_analyzer" if module else "log-analyzer"
            print(
                "$ " + shown + " " + " ".join(args).replace(str(log), ".qa/server.log")
            )
            print(result.stdout, end="\n")
            return result.stdout

        print("Actual installed-wheel demonstration; synthetic input only.")
        print("Temporary input path normalized to .qa/server.log.\n")
        assert run(["--version"]).strip() == "1.0.0"
        assert "analyze" in run(["--help"], module=True)
        run(["analyze", str(log)])
        data = json.loads(run(["analyze", str(log), "--format", "json"]))
        assert data["file"] == {
            "total_lines": 13,
            "valid_records": 9,
            "malformed_records": 4,
        }
        assert data["matched"]["records"] == 9
        assert data["matched"]["error_count"] == 5
        assert data["matched"]["error_rate"] == 5 / 9
        assert data["matched"]["top_errors"][0] == {
            "message": "Request failed",
            "count": 2,
        }
        filtered = json.loads(
            run(
                [
                    "analyze",
                    str(log),
                    "--level",
                    "ERROR",
                    "--since",
                    "2026-12-01T13:02:00Z",
                    "--until",
                    "2026-12-01T13:04:00Z",
                    "--top",
                    "1",
                    "--format",
                    "json",
                ],
                module=True,
            )
        )
        assert filtered["file"] == data["file"]
        assert filtered["matched"]["records"] == 1
        assert filtered["matched"]["error_rate"] == 1.0
        print("PASS: console/module entry points, JSON, combined filters, exact top")
        print("messages, malformed recovery, unchanged source SHA-256 and mtime.")
        print("Runtime dependencies: none.")


if __name__ == "__main__":
    main()
