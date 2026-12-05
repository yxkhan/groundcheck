"""Bundled example cases and the machinery that checks the checker against them.

`python -m groundcheck demo` and the unit tests both run through `evaluate_case`, so the demo
doubles as a regression suite.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .checker import check
from .models import Config, Report

EXAMPLES_DIR = Path(__file__).resolve().parent / "examples"


@dataclass
class Case:
    id: str
    description: str
    reference: str
    answer: str
    question: str | None
    expect: dict


def load_cases(path: Path | None = None) -> list[Case]:
    path = path or EXAMPLES_DIR / "cases.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = []
    for c in raw:
        reference = (path.parent / c["reference"]).read_text(encoding="utf-8")
        cases.append(Case(id=c["id"], description=c.get("description", ""), reference=reference,
                          answer=c["answer"], question=c.get("question"), expect=c.get("expect", {})))
    return cases


def evaluate_case(case: Case, config: Config | None = None) -> tuple[Report, list[str]]:
    """Run a case; return the report and a list of human-readable expectation failures."""
    report = check(case.reference, case.answer, case.question, config)
    verdicts = [c.verdict.value for c in report.claims]
    e, failures = case.expect, []

    if "overall" in e and report.summary.overall.value != e["overall"]:
        failures.append(f"overall: expected {e['overall']}, got {report.summary.overall.value}")
    if "claims" in e and verdicts != e["claims"]:
        failures.append(f"claim verdicts: expected {e['claims']}, got {verdicts}")
    if "off_topic_answer" in e and report.summary.off_topic_answer != e["off_topic_answer"]:
        failures.append(f"off_topic_answer: expected {e['off_topic_answer']}")
    for needle in e.get("omission_contains", []):
        if not any(needle.lower() in o.fact.lower() for o in report.omissions):
            failures.append(f"expected an omission mentioning '{needle}'")
    return report, failures
