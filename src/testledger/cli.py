"""testledger CLI: scan / check / init. Reads local files only."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import (
    DEFAULT_BUDGET, attach_timings, build_report, check_budget,
    parse_timing_stats, parse_timings, render_markdown, scan,
)

CONFIG_NAME = "testledger.json"


def _load_budget(root: Path, args: argparse.Namespace) -> dict:
    budget = dict(DEFAULT_BUDGET)
    cfg = Path(args.config) if args.config else root / CONFIG_NAME
    if cfg.is_file():
        budget.update(json.loads(cfg.read_text(encoding="utf-8")))
    for key in DEFAULT_BUDGET:
        val = getattr(args, key, None)
        if val is not None:
            budget[key] = val
    return budget


def _run(args: argparse.Namespace) -> tuple[dict, list[str]]:
    root = Path(args.path)
    inv = scan(root)
    ranked = []
    stats = {}
    if args.timings:
        ranked = attach_timings(inv, parse_timings(Path(args.timings)))
        stats = parse_timing_stats(Path(args.timings))
    report = build_report(inv, ranked, stats)
    failures = check_budget(inv, ranked, _load_budget(root if root.is_dir() else root.parent, args))
    return report, failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="testledger",
        description="Inventory your tests, rank the slow ones, gate the budget. "
                    "Local files only — nothing is sent anywhere.",
    )
    parser.add_argument("--version", action="version", version=f"testledger {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name, help_text in (
        ("scan", "inventory tests and print a report"),
        ("check", "scan and FAIL (exit 1) when a budget is exceeded"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("path", nargs="?", default=".", help="project root (default: .)")
        p.add_argument("--timings", help="JUnit XML / Playwright JSON / Vitest JSON / CSV timing log")
        p.add_argument("--format", choices=["md", "json"], default="md")
        p.add_argument("--out", help="write report to this file instead of stdout")
        p.add_argument("--config", help=f"budget config (default: <path>/{CONFIG_NAME})")
        p.add_argument("--total-seconds", type=float, dest="total_seconds")
        p.add_argument("--per-test-seconds", type=float, dest="per_test_seconds")
        p.add_argument("--max-sleeps", type=int, dest="max_sleeps")
        p.add_argument("--max-e2e-cases", type=int, dest="max_e2e_cases")
        p.add_argument("--max-e2e-files", type=int, dest="max_e2e_files")

    p_init = sub.add_parser("init", help=f"write a starter {CONFIG_NAME}")
    p_init.add_argument("path", nargs="?", default=".")

    args = parser.parse_args(argv)

    if args.cmd == "init":
        dest = Path(args.path) / CONFIG_NAME
        if dest.exists():
            print(f"{dest} already exists; not overwriting", file=sys.stderr)
            return 1
        dest.write_text(json.dumps({
            "total_seconds": 600,
            "per_test_seconds": 60,
            "max_sleeps": 0,
            "max_e2e_cases": 50,
        }, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {dest} — tune the numbers, then run: testledger check .")
        return 0

    report, failures = _run(args)
    text = json.dumps(report, indent=2, ensure_ascii=False) if args.format == "json" \
        else render_markdown(report)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    if args.cmd == "check":
        if failures:
            for f in failures:
                print(f"FAIL {f}", file=sys.stderr)
            return 1
        print("PASS budgets within limits", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
