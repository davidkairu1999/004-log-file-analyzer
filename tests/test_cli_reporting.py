"""Machine-readable output and terminal-safe command-line behavior."""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from log_analyzer import cli
from log_analyzer.analyzer import analyze_stream
from log_analyzer.models import Filters
from log_analyzer.reporting import render_json, render_text, report_data


def test_text_and_json_describe_the_same_result():
    result = analyze_stream(
        io.BytesIO(
            b"2026-12-01T12:00:00Z INFO Ready\n"
            b"2026-12-01T12:00:01Z ERROR Synthetic failure\n"
            b"bad line\n"
        )
    )
    filters = Filters()
    data = report_data(result, filters, 5)
    assert json.loads(render_json(result, filters, 5)) == data
    assert data["file"] == {
        "total_lines": 3,
        "valid_records": 2,
        "malformed_records": 1,
    }
    assert data["matched"]["records"] == 2
    assert data["matched"]["error_count"] == 1
    assert data["matched"]["error_rate"] == 0.5
    assert data["matched"]["top_errors"] == [
        {"message": "Synthetic failure", "count": 1}
    ]
    text = render_text(result, filters, 5)
    assert "50.00%" in text
    assert "Synthetic failure" in text
    assert "2026-12-01T12:00:00Z" in text
    assert "2026-12-01T12:00:01Z" in text
    for level in ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]:
        assert level in text


def test_controls_are_escaped_without_changing_json_message_values():
    message = "Danger\x1b[31m\x07\x7f\x85\u202e\u2028"
    result = analyze_stream(
        io.BytesIO(f"2026-12-01T12:00:00Z ERROR {message}\n".encode())
    )
    text = render_text(result, Filters(), 5)
    encoded = render_json(result, Filters(), 5)
    for unsafe in ["\x1b", "\x07", "\x7f", "\x85", "\u202e", "\u2028"]:
        assert unsafe not in text
        assert unsafe not in encoded
    assert json.loads(encoded)["matched"]["top_errors"][0]["message"] == message


def test_empty_reports_are_valid_and_explain_no_matches():
    result = analyze_stream(io.BytesIO())
    data = json.loads(render_json(result, Filters(), 5))
    assert data["matched"]["records"] == 0
    assert data["matched"]["error_rate"] == 0
    assert data["matched"]["earliest"] is None
    assert data["matched"]["latest"] is None
    assert data["matched"]["top_errors"] == []
    assert "no" in render_text(result, Filters(), 5).lower()


def test_cli_json_has_no_diagnostics_on_stdout(tmp_path, capsys):
    path = tmp_path / "synthetic.log"
    path.write_text("bad\n2026-12-01T12:00:00Z ERROR Synthetic failure\n")
    assert cli.main(["analyze", str(path), "--format", "json"]) == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["file"]["malformed_records"] == 1
    assert data["matched"]["error_count"] == 1
    assert captured.err == ""


def test_cli_combined_filters_and_top_are_reflected_in_json(tmp_path, capsys):
    path = tmp_path / "synthetic.log"
    path.write_text(
        "2026-12-01T12:00:00Z ERROR First\n"
        "2026-12-01T12:01:00Z INFO Middle\n"
        "2026-12-01T12:02:00Z ERROR Last\n"
    )
    assert (
        cli.main(
            [
                "analyze",
                str(path),
                "--level",
                "ERROR",
                "--since",
                "2026-12-01T14:00:00+02:00",
                "--until",
                "2026-12-01T12:02:00Z",
                "--top",
                "1",
                "--format",
                "json",
            ]
        )
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    assert data["file"]["valid_records"] == 3
    assert data["filters"]["level"] == "ERROR"
    assert data["filters"]["since"] == "2026-12-01T12:00:00Z"
    assert data["matched"]["records"] == 1
    assert data["matched"]["top_errors"] == [{"message": "First", "count": 1}]


@pytest.mark.parametrize("top", ["0", "-1", "101", "1.5", "many"])
def test_cli_rejects_invalid_top(top, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(["analyze", "synthetic.log", "--top", top])
    assert error.value.code == 2
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["analyze"],
        ["analyze", "synthetic.log", "--level", "TRACE"],
        ["analyze", "synthetic.log", "--since", "yesterday"],
        [
            "analyze",
            "synthetic.log",
            "--since",
            "2026-12-02T00:00:00Z",
            "--until",
            "2026-12-01T00:00:00Z",
        ],
    ],
)
def test_cli_usage_errors_exit_two(arguments, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err


def test_cli_missing_path_and_invalid_option_escape_diagnostics(tmp_path, capsys):
    path = tmp_path / "missing\x1b[31m\u202e.log"
    assert cli.main(["analyze", str(path), "--format", "json"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err
    assert "\x1b" not in captured.err and "\u202e" not in captured.err
    with pytest.raises(SystemExit):
        cli.main(["analyze", str(path), "--level", "\x1b[31m"])
    assert "\x1b" not in capsys.readouterr().err


def test_cli_io_error_has_no_partial_json(tmp_path, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise OSError("Synthetic read failure\x1b[31m")

    monkeypatch.setattr(cli, "analyze_file", fail)
    assert (
        cli.main(["analyze", str(tmp_path / "synthetic.log"), "--format", "json"]) == 1
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Synthetic read failure" in captured.err
    assert "\x1b" not in captured.err


def test_cli_reports_output_encoding_failure(tmp_path, monkeypatch, capsys):
    path = tmp_path / "synthetic.log"
    path.write_text("2026-12-01T12:00:00Z ERROR Synthetic caf\u00e9 failure\n")
    with io.TextIOWrapper(io.BytesIO(), encoding="ascii") as output:
        with monkeypatch.context() as patch:
            patch.setattr(sys, "stdout", output)
            code = cli.main(["analyze", str(path)])
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "output failed" in captured.err
    assert "ascii" in captured.err


@pytest.mark.parametrize("failure_point", ["write", "flush"])
def test_cli_reports_output_io_failure(tmp_path, monkeypatch, capsys, failure_point):
    path = tmp_path / "synthetic.log"
    path.write_text("2026-12-01T12:00:00Z INFO Synthetic ready\n")

    class FailingOutput:
        def write(self, text):
            if failure_point == "write":
                raise OSError("Synthetic output failure\x1b[31m")
            return len(text)

        def flush(self):
            if failure_point == "flush":
                raise OSError("Synthetic flush failure\x1b[31m")

    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", FailingOutput())
        code = cli.main(["analyze", str(path), "--format", "json"])
    assert code == 1
    captured = capsys.readouterr()
    assert "output failed" in captured.err
    assert "\x1b" not in captured.err


@pytest.mark.parametrize("option", ["--help", "--version"])
def test_help_and_version_exit_success(option, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main([option])
    assert error.value.code == 0
    captured = capsys.readouterr()
    assert captured.out and not captured.err


def test_installed_console_and_module_entry_points(tmp_path):
    path = tmp_path / "synthetic.log"
    path.write_text("2026-12-01T12:00:00Z CRITICAL Synthetic outage\n")
    console = Path(sys.executable).parent / (
        "log-analyzer.exe" if sys.platform == "win32" else "log-analyzer"
    )
    commands = [[str(console)], [sys.executable, "-m", "log_analyzer"]]
    for command in commands:
        process = subprocess.run(
            [*command, "analyze", str(path), "--format", "json"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert process.returncode == 0, process.stderr
        assert process.stderr == ""
        assert json.loads(process.stdout)["matched"]["error_count"] == 1


def test_closed_stdout_pipe_exits_one_without_shutdown_traceback(tmp_path):
    path = tmp_path / "synthetic.log"
    # Exceed ordinary pipe capacity so the producer cannot finish before closure.
    with path.open("w") as source:
        for index in range(100):
            source.write(f"2026-12-01T12:00:00Z ERROR {index}: {'x' * 16_384}\n")
    with subprocess.Popen(
        [sys.executable, "-m", "log_analyzer", "analyze", str(path), "--top", "100"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        assert process.stdout is not None
        process.stdout.close()
        process.stdout = None
        _, diagnostic = process.communicate(timeout=10)
    assert process.returncode == 1, diagnostic
    assert "output failed" in diagnostic
    assert "Exception ignored" not in diagnostic
    assert "Traceback" not in diagnostic
