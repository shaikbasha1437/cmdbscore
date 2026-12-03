"""Command line interface."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

from . import __version__
from .config import DIMENSIONS, default_config_yaml, load_config
from .errors import CmdbScoreError
from .loader import load_inventory
from .report import to_failing_csv, to_html, to_json, to_markdown, to_table
from .sample import SAMPLE_AS_OF, write_sample
from .scoring import score_inventory


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cmdbscore",
        description="Score the health of an exported CMDB: completeness, duplicates, staleness, "
        "orphans, correctness and optional CSDM alignment.",
    )
    parser.add_argument("--version", action="version", version=f"cmdbscore {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    s = sub.add_parser(
        "score",
        help="score CI exports",
        description="Read CSV or JSON exports of configuration items and score them.",
    )
    s.add_argument("paths", nargs="+", help="CI export files, or folders holding .csv/.json files")
    s.add_argument(
        "-r", "--relationships", action="append", default=[], metavar="FILE",
        help="relationship export (parent, child, type); repeatable. Files named cmdb_rel_* "
        "among the paths are detected automatically",
    )  # fmt: skip
    s.add_argument("-c", "--config", metavar="FILE", help="YAML or JSON configuration file")
    s.add_argument(
        "--as-of", metavar="YYYY-MM-DD", help="date to measure staleness from (default: today, UTC)"
    )
    s.add_argument("--csdm", action="store_true", help="also run the CSDM alignment checks")
    s.add_argument(
        "--format", choices=["table", "json", "markdown", "html", "csv", "none"], default="table",
        help="what to print on standard output (default: table)",
    )  # fmt: skip
    s.add_argument("--json", metavar="FILE", help="also write the JSON report to FILE")
    s.add_argument("--markdown", metavar="FILE", help="also write a Markdown summary to FILE")
    s.add_argument("--html", metavar="FILE", help="also write a self-contained HTML report to FILE")
    s.add_argument(
        "--failing-csv", metavar="FILE", help="also write the failing CIs with reasons to FILE"
    )
    s.add_argument(
        "--github-summary",
        action="store_true",
        help="append the Markdown summary to $GITHUB_STEP_SUMMARY",
    )
    s.add_argument(
        "--top",
        type=int,
        default=15,
        metavar="N",
        help="rows of failing items in the table (default 15)",
    )
    s.add_argument(
        "--fail-under",
        type=float,
        metavar="SCORE",
        help="exit with status 1 when the overall score is below SCORE",
    )
    s.add_argument(
        "--min-dimension", action="append", default=[], metavar="NAME=SCORE",
        help="exit with status 1 when a dimension scores below SCORE, e.g. duplicates=90; repeatable",
    )  # fmt: skip

    i = sub.add_parser("init-config", help="print the default configuration as YAML")
    i.add_argument(
        "-o", "--output", metavar="FILE", help="write to FILE instead of standard output"
    )

    g = sub.add_parser(
        "sample",
        help="write the synthetic sample export",
        description=f"Write a synthetic sample export (scored as of {SAMPLE_AS_OF}) into a folder.",
    )
    g.add_argument("directory", help="folder to create or fill")
    return parser


def _write(path: str, text: str) -> None:
    try:
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    except OSError as exc:
        raise CmdbScoreError(f"cannot write {path}: {exc.strerror or exc}") from exc


def _parse_min_dimension(items: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in items:
        name, sep, value = item.partition("=")
        name = name.strip().lower()
        if not sep or name not in DIMENSIONS:
            raise CmdbScoreError(
                f"--min-dimension expects NAME=SCORE with NAME one of {', '.join(DIMENSIONS)}"
            )
        try:
            out[name] = float(value)
        except ValueError as exc:
            raise CmdbScoreError(f"--min-dimension {item}: score must be a number") from exc
    return out


def _run_score(args: argparse.Namespace) -> int:
    minimums = _parse_min_dimension(args.min_dimension)
    cfg = load_config(args.config)
    if args.csdm:
        cfg["csdm"]["enabled"] = True
    as_of = args.as_of or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    inventory, _ = load_inventory(args.paths, cfg, args.relationships)
    try:
        result = score_inventory(inventory, cfg, as_of)
    except ValueError as exc:
        raise CmdbScoreError(str(exc)) from exc

    if args.json:
        _write(args.json, to_json(result))
    if args.markdown:
        _write(args.markdown, to_markdown(result))
    if args.html:
        _write(args.html, to_html(result))
    if args.failing_csv:
        _write(args.failing_csv, to_failing_csv(result))
    if args.github_summary:
        target = os.environ.get("GITHUB_STEP_SUMMARY")
        if target:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(to_markdown(result) + "\n")
        else:
            print("cmdbscore: GITHUB_STEP_SUMMARY is not set; summary not written", file=sys.stderr)

    out = {
        "table": lambda: to_table(result, args.top),
        "json": lambda: to_json(result),
        "markdown": lambda: to_markdown(result),
        "html": lambda: to_html(result),
        "csv": lambda: to_failing_csv(result),
        "none": lambda: "",
    }[args.format]()
    sys.stdout.write(out)

    failures = []
    if args.fail_under is not None and result["summary"]["overall"] < args.fail_under:
        failures.append(
            f"overall score {result['summary']['overall']:.1f} is below {args.fail_under:g}"
        )
    by_id = {d["id"]: d for d in result["dimensions"]}
    for name, minimum in minimums.items():
        dim = by_id.get(name)
        if dim is not None and dim["score"] < minimum:
            failures.append(f"{name} score {dim['score']:.1f} is below {minimum:g}")
    for message in failures:
        print(f"cmdbscore: FAIL: {message}", file=sys.stderr)
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "score":
            return _run_score(args)
        if args.command == "init-config":
            text = default_config_yaml()
            if args.output:
                _write(args.output, text)
            else:
                sys.stdout.write(text)
            return 0
        if args.command == "sample":
            for path in write_sample(args.directory):
                print(path)
            print(f"Score it with: cmdbscore score {args.directory} --as-of {SAMPLE_AS_OF}")
            return 0
    except CmdbScoreError as exc:
        print(f"cmdbscore: error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:  # pragma: no cover
        return 0
    return 2  # pragma: no cover


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
