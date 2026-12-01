"""Argument handling and diagnostic boundaries for the command-line tool."""

import argparse
import sys
from pathlib import Path

from log_analyzer import __version__
from log_analyzer.analyzer import analyze_file
from log_analyzer.models import LEVELS, Filters
from log_analyzer.parser import parse_timestamp
from log_analyzer.reporting import render_json, render_text, safe_text


class SafeArgumentParser(argparse.ArgumentParser):
    """Sanitize user-derived argument errors before argparse prints them."""

    def error(self, message: str) -> None:
        super().error(safe_text(message))


def positive_top(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "top must be an integer from 1 to 100"
        ) from error
    if not 1 <= number <= 100:
        raise argparse.ArgumentTypeError("top must be an integer from 1 to 100")
    return number


def timestamp_argument(value: str):
    try:
        return parse_timestamp(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def build_parser() -> argparse.ArgumentParser:
    parser = SafeArgumentParser(
        prog="log-analyzer", description="Analyze one explicit structured log file."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    analyze = commands.add_parser("analyze", help="Read a regular UTF-8 log file")
    analyze.add_argument("file", type=Path)
    analyze.add_argument("--level", choices=LEVELS)
    analyze.add_argument("--since", type=timestamp_argument)
    analyze.add_argument("--until", type=timestamp_argument)
    analyze.add_argument("--top", type=positive_top, default=5)
    analyze.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        filters = Filters(level=args.level, since=args.since, until=args.until)
    except ValueError as error:
        parser.error(str(error))
    try:
        result = analyze_file(args.file, filters)
    except OSError as error:
        print(f"log-analyzer: {safe_text(str(error))}", file=sys.stderr)
        return 1
    renderer = render_json if args.format == "json" else render_text
    try:
        print(renderer(result, filters, args.top), flush=True)
    except BrokenPipeError as error:
        # Close the failed pipe so interpreter shutdown does not retry its buffer.
        try:
            sys.stdout.close()
        except OSError:
            pass
        print(f"log-analyzer: output failed: {safe_text(str(error))}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as error:
        print(f"log-analyzer: output failed: {safe_text(str(error))}", file=sys.stderr)
        return 1
    return 0
