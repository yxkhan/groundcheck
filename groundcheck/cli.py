"""Command line interface:  python -m groundcheck {check,demo,serve}"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

from .cases import evaluate_case, load_cases
from .checker import check
from .models import Config, Overall
from .report import render_text


def _read(path: str) -> str:
    return sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")


def _use_color(stream) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ


def cmd_check(args: argparse.Namespace) -> int:
    if args.reference == "-" and args.answer == "-":
        print("error: only one of --reference / --answer can read from stdin", file=sys.stderr)
        return 2
    cfg = replace(Config(), use_windows=args.windows, omissions_affect_verdict=args.strict_omissions)
    answer = args.answer_text if args.answer_text is not None else _read(args.answer)
    try:
        report = check(_read(args.reference), answer, args.question, cfg)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(render_text(report, color=_use_color(sys.stdout)), end="")
    if args.exit_zero:
        return 0
    return 1 if report.summary.overall is Overall.FAIL else 0


def cmd_demo(args: argparse.Namespace) -> int:
    color = _use_color(sys.stdout)
    cases = load_cases(Path(args.cases) if args.cases else None)
    failed = 0
    for case in cases:
        report, failures = evaluate_case(case)
        mark = "PASS" if not failures else "FAIL"
        failed += bool(failures)
        print(f"\n=== {case.id}: {case.description}")
        if case.question:
            print(f"Q: {case.question}")
        print(f"A: {case.answer}\n")
        print(render_text(report, color=color), end="")
        print(f"-> self-check {mark}" + ("" if not failures else ": " + "; ".join(failures)))
    print(f"\n{len(cases) - failed}/{len(cases)} example cases behave as expected.")
    return 1 if failed else 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    serve(args.host, args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="groundcheck", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("check", help="check an answer against a reference document")
    c.add_argument("--reference", "-r", required=True, help="path to the reference text ('-' for stdin)")
    group = c.add_mutually_exclusive_group(required=True)
    group.add_argument("--answer", "-a", help="path to the AI answer ('-' for stdin)")
    group.add_argument("--answer-text", help="the AI answer as a string")
    c.add_argument("--question", "-q", help="the customer's question (sharpens omission detection)")
    c.add_argument("--format", "-f", choices=["text", "json"], default="text")
    c.add_argument("--windows", action="store_true", help="let a claim be backed by two adjacent sentences (more lenient)")
    c.add_argument("--strict-omissions", action="store_true", help="downgrade PASS to REVIEW when a key fact is omitted")
    c.add_argument("--exit-zero", action="store_true", help="always exit 0 (default: exit 1 on FAIL)")
    c.set_defaults(func=cmd_check)

    d = sub.add_parser("demo", help="run the bundled example cases and verify the expected verdicts")
    d.add_argument("--cases", help="path to an alternative cases.json")
    d.set_defaults(func=cmd_demo)

    s = sub.add_parser("serve", help="start the local web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
