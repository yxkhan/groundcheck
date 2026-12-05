"""Typed data structures shared across the package."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Verdict(str, Enum):
    SUPPORTED = "SUPPORTED"          # the reference backs the whole claim
    PARTIAL = "PARTIAL"              # part is backed, part is not (e.g. an invented number)
    UNSUPPORTED = "UNSUPPORTED"      # on topic, but the reference never says it
    CONTRADICTED = "CONTRADICTED"    # the reference says something incompatible
    OFF_TOPIC = "OFF_TOPIC"          # nothing in the reference relates to it
    NOT_A_CLAIM = "NOT_A_CLAIM"      # greeting, question, filler: nothing to check


class Overall(str, Enum):
    PASS = "PASS"
    REVIEW = "REVIEW"
    FAIL = "FAIL"


@dataclass(frozen=True)
class Config:
    """Tunable thresholds. Defaults were chosen against examples/cases.json."""

    supported_coverage: float = 0.75    # weighted term coverage needed for SUPPORTED
    partial_coverage: float = 0.40      # ... for PARTIAL
    off_topic_coverage: float = 0.10    # below this the claim is unrelated to the reference
    contradiction_min_coverage: float = 0.50  # topic must match before we call a contradiction
    use_windows: bool = False           # also match claims against 2 adjacent reference sentences (more lenient)
    window_gain: float = 0.15           # a window must beat the best single sentence by this much
    misplaced_min_idf: float = 2.0      # a missing term this specific, found elsewhere in the reference, caps SUPPORTED
    omission_coverage: float = 0.60     # a required fact counts as mentioned at this coverage
    max_omissions: int = 5              # cap on listed omissions
    omissions_affect_verdict: bool = False  # omissions are advisory unless this is set
    max_input_chars: int = 200_000


@dataclass
class Evidence:
    sentence_ids: list[int]
    text: str
    section: str = ""


@dataclass
class ClaimResult:
    id: int
    text: str
    verdict: Verdict
    coverage: float = 0.0
    evidence: Evidence | None = None
    reasons: list[str] = field(default_factory=list)
    missing_terms: list[str] = field(default_factory=list)


@dataclass
class Omission:
    fact: str
    section: str
    severity: str            # "high" (number / restriction) or "low"
    missing_terms: list[str]
    sentence_id: int


@dataclass
class Summary:
    claims_checked: int
    supported: int
    partial: int
    unsupported: int
    contradicted: int
    off_topic: int
    skipped: int
    grounding_score: float   # (supported + 0.5 * partial) / checked ; 1.0 when nothing to check
    overall: Overall
    off_topic_answer: bool   # True when the whole answer barely touches the reference


@dataclass
class Report:
    summary: Summary
    claims: list[ClaimResult]
    omissions: list[Omission]

    def to_dict(self) -> dict[str, Any]:
        def enc(o: Any) -> Any:
            if isinstance(o, Enum):
                return o.value
            if isinstance(o, dict):
                return {k: enc(v) for k, v in o.items()}
            if isinstance(o, list):
                return [enc(v) for v in o]
            return o

        return enc(asdict(self))
