"""Deterministic groundedness checker.

Pipeline
--------
1. Split the *answer* into atomic claims; split the *reference* into sentences.
2. For every claim find the best-matching evidence span (one sentence, or two
   adjacent ones) using IDF-weighted term coverage, so rare words such as
   "express" or "prepaid" count for more than common ones such as "item".
3. Apply independent, explainable rules on top of the match:
     * quantities  - "10 days" vs "5 business days"  -> CONTRADICTED / PARTIAL
     * negation    - "can be refunded" vs "non-refundable" -> CONTRADICTED
     * antonyms    - "after 30 days" vs "within 30 days"   -> CONTRADICTED
     * scope       - "all items" vs "only unused items"    -> PARTIAL
4. Optionally list required facts from the reference the answer left out.

No network, no models: same input always gives the same output, and every
verdict carries the evidence and reasons that produced it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from .models import (
    ClaimResult, Config, Evidence, Omission, Overall, Report, Summary, Verdict,
)
from .text import (
    ANTONYM_PAIRS, ANTONYM_PAIRS_LOOSE, SCOPE_LIMITERS, SCOPE_WIDENERS, Quantity, Sentence, content_terms,
    extract_quantities, has_negation, raw_words, split_claims, split_document,
    split_sentences, surface_map,
)

_PLEASANTRY = re.compile(
    r"^(hi|hello|hey|dear|thanks|thank you|sorry|apologies|i hope|hope this|let me know|feel free|"
    r"is there anything|happy to help|glad to help|have a (great|nice)|best regards|regards|sincerely|cheers)\b",
    re.IGNORECASE,
)
_RESTRICTIVE = re.compile(
    r"\b(must|required|only|except|unless|cannot|can't|not|never|no|non|exclud\w*|ineligible|"
    r"final sale|at least|maximum|minimum|limit\w*)\b",
    re.IGNORECASE,
)
_GENERIC = frozenset({"day", "business", "hour", "week", "month", "year", "within", "percent", "usd"})
_SIGNAL = re.compile(r"\b(within|deadline|fee|free|costs?|charge[sd]?)\b", re.IGNORECASE)


# --------------------------------------------------------------------------- #
# Reference index
# --------------------------------------------------------------------------- #

@dataclass
class Span:
    ids: tuple[int, ...]
    coverage: float
    missing: list[str]


class ReferenceIndex:
    def __init__(self, text: str):
        self.sentences: list[Sentence] = split_document(text)
        self.terms = [content_terms(s.text) for s in self.sentences]
        self.quantities = [extract_quantities(s.text) for s in self.sentences]
        self.n = len(self.sentences)
        self.df = Counter(t for ts in self.terms for t in ts)
        self.vocab = set(self.df)

    def idf(self, term: str) -> float:
        return math.log((self.n + 1) / (self.df.get(term, 0) + 1)) + 1.0

    def coverage(self, claim_terms: set[str], available: set[str]) -> float:
        total = sum(self.idf(t) for t in claim_terms)
        if total == 0:
            return 0.0
        hit = sum(self.idf(t) for t in claim_terms if t in available)
        return hit / total

    def missing(self, claim_terms: set[str], available: set[str]) -> list[str]:
        return sorted((t for t in claim_terms if t not in available), key=lambda t: -self.idf(t))

    def best_span(self, claim_terms: set[str], cfg: Config) -> Span | None:
        if not self.sentences:
            return None
        singles = [(self.coverage(claim_terms, ts), (i,)) for i, ts in enumerate(self.terms)]
        best_cov, best_ids = max(singles, key=lambda x: (x[0], -x[1][0]))
        pairs = []
        for i in range(self.n - 1 if cfg.use_windows else 0):
            if self.sentences[i].section == self.sentences[i + 1].section:
                pairs.append((self.coverage(claim_terms, self.terms[i] | self.terms[i + 1]), (i, i + 1)))
        if pairs:
            pair_cov, pair_ids = max(pairs, key=lambda x: (x[0], -x[1][0]))
            if pair_cov >= best_cov + cfg.window_gain:
                best_cov, best_ids = pair_cov, pair_ids
        available: set[str] = set().union(*(self.terms[i] for i in best_ids))
        return Span(ids=best_ids, coverage=best_cov, missing=self.missing(claim_terms, available))

    def span_text(self, ids: tuple[int, ...]) -> str:
        return " ".join(self.sentences[i].text for i in ids)

    def span_quantities(self, ids: tuple[int, ...]) -> list[Quantity]:
        return [q for i in ids for q in self.quantities[i]]

    def sentence_with_best_overlap(self, ids: tuple[int, ...], claim_terms: set[str]) -> int:
        return max(ids, key=lambda i: (self.coverage(claim_terms, self.terms[i]), -i))


# --------------------------------------------------------------------------- #
# Claim verification
# --------------------------------------------------------------------------- #

def _is_checkable(text: str, terms: set[str], quantities: list[Quantity]) -> bool:
    if text.rstrip().endswith("?") or _PLEASANTRY.match(text.strip()):
        return False
    return len(terms) >= 2 or bool(quantities)


def _antonym_hit(claim_words: set[str], evidence_words: set[str], pairs=ANTONYM_PAIRS) -> tuple[str, str] | None:
    for a, b in pairs:
        for x, y in ((a, b), (b, a)):
            if x in claim_words and x not in evidence_words and y in evidence_words and y not in claim_words:
                return x, y
    return None


def _quantity_findings(claim_q: list[Quantity], span_q: list[Quantity], pool_q: list[Quantity]):
    """Split claim quantities into matched / conflicting / unverifiable.

    The sentence backing the claim has the last word: if it states a different figure in the same
    unit, that is a conflict even when some other sentence happens to contain the claimed figure.
    """
    matched, conflicting, unverified = [], [], []
    for q in claim_q:
        span_same = [e for e in span_q if e.unit == q.unit]
        if any(e.contains(q) for e in span_q):
            matched.append(q)
        elif span_same:                                  # the backing sentence gives a different figure
            conflicting.append((q, span_same[0]))
        elif any(e.contains(q) for e in pool_q):         # figure stated in another related sentence
            matched.append(q)
        elif any(e.unit == q.unit for e in pool_q):
            conflicting.append((q, next(e for e in pool_q if e.unit == q.unit)))
        else:
            unverified.append(q)
    return matched, conflicting, unverified


def verify_claim(claim_id: int, text: str, index: ReferenceIndex, cfg: Config) -> ClaimResult:
    terms = content_terms(text)
    claim_q = extract_quantities(text)
    if not _is_checkable(text, terms, claim_q):
        return ClaimResult(id=claim_id, text=text, verdict=Verdict.NOT_A_CLAIM,
                           reasons=["Greeting, question or filler: nothing to verify."])

    span = index.best_span(terms, cfg)
    cov = span.coverage if span else 0.0
    surf = surface_map(text)
    show = lambda ts: [surf.get(t, t) for t in ts]  # noqa: E731
    if span is None or cov < cfg.off_topic_coverage:
        if claim_q:  # asserts a figure the reference never mentions: policy-shaped, so UNSUPPORTED
            return ClaimResult(id=claim_id, text=text, verdict=Verdict.UNSUPPORTED, coverage=round(cov, 2),
                               missing_terms=sorted(show(terms)),
                               reasons=["No related content in the reference, and it asserts a figure: "
                                        + ", ".join(str(q) for q in claim_q) + "."])
        return ClaimResult(id=claim_id, text=text, verdict=Verdict.OFF_TOPIC, coverage=round(cov, 2),
                           missing_terms=sorted(show(terms)),
                           reasons=["Nothing in the reference relates to this statement."])

    # Sentences that are relevant enough to confirm *or* contradict the claim.
    related: dict[int, bool] = {}   # sentence id -> strong enough to contradict on polarity/antonyms
    for i, sent_terms in enumerate(index.terms):
        c = index.coverage(terms, sent_terms)
        shared_idf = sum(index.idf(t) for t in terms & sent_terms)
        sentence_covered = index.coverage(sent_terms, terms) if sent_terms else 0.0
        strong = c >= cfg.contradiction_min_coverage or (sentence_covered >= 0.7 and shared_idf >= 2.0)
        if strong or c >= cfg.partial_coverage or i in span.ids:
            related[i] = strong
    pool_ids = tuple(sorted(related))

    reasons: list[str] = []
    claim_words, claim_neg = raw_words(text), has_negation(text)
    conflict_sentence: int | None = None

    matched_q, conflicting_q, unverified_q = _quantity_findings(claim_q, index.span_quantities(span.ids),
                                                                  index.span_quantities(pool_ids))
    if conflicting_q:
        for q, e in conflicting_q:
            reasons.append(f"Number conflict: answer says '{q}', reference says '{e}'.")
        conflict_sentence = next((i for i in pool_ids
                                  if any(e.unit == conflicting_q[0][0].unit for e in index.quantities[i])), None)
    for i in pool_ids:
        if not related[i]:
            continue
        ref_text = index.sentences[i].text
        if has_negation(ref_text) != claim_neg:
            reasons.append(f"Polarity conflict: reference says \"{ref_text}\"")
            conflict_sentence = i if conflict_sentence is None else conflict_sentence
            break
    if conflict_sentence is None:
        for i, sent_terms in enumerate(index.terms):
            if sum(index.idf(t) for t in terms & sent_terms) < 1.5 and not related.get(i):
                continue
            anto = _antonym_hit(claim_words, raw_words(index.sentences[i].text),
                                ANTONYM_PAIRS if related.get(i) else ANTONYM_PAIRS_LOOSE)
            if anto:
                reasons.append(f"Opposite terms: answer uses '{anto[0]}', reference uses '{anto[1]}' "
                               f"(\"{index.sentences[i].text}\").")
                conflict_sentence = i
                break

    if conflict_sentence is not None:
        ids = (conflict_sentence,)
        ev = Evidence(sentence_ids=list(ids), text=index.span_text(ids), section=index.sentences[ids[0]].section)
        return ClaimResult(id=claim_id, text=text, verdict=Verdict.CONTRADICTED, coverage=round(cov, 2),
                           evidence=ev, reasons=reasons, missing_terms=show(span.missing))

    ev = Evidence(sentence_ids=list(span.ids), text=index.span_text(span.ids),
                  section=index.sentences[span.ids[0]].section)
    base = dict(id=claim_id, text=text, coverage=round(cov, 2), evidence=ev, missing_terms=show(span.missing))

    for q in unverified_q:
        reasons.append(f"Number not in reference: '{q}'.")
    widened = bool(claim_words & SCOPE_WIDENERS) and bool(raw_words(ev.text) & SCOPE_LIMITERS) \
        and not (claim_words & SCOPE_LIMITERS)
    if widened:
        reasons.append("Overgeneralises: the reference limits this with 'only/except/unless'.")

    misplaced = [t for t in span.missing if index.df.get(t, 0) >= 1 and index.idf(t) >= cfg.misplaced_min_idf]
    if misplaced:
        reasons.append("Mixes in terms the reference uses elsewhere, not in the sentence that backs this: "
                       + ", ".join(show(misplaced)[:3]) + ".")

    if cov >= cfg.supported_coverage and not unverified_q and not widened and not misplaced:
        return ClaimResult(verdict=Verdict.SUPPORTED, reasons=["Stated in the reference."], **base)
    if span.missing:
        reasons.append("Not found in reference: " + ", ".join(show(span.missing)[:5]) + ".")
    if cov >= cfg.partial_coverage:
        return ClaimResult(verdict=Verdict.PARTIAL, reasons=reasons, **base)
    reasons.insert(0, "The reference does not say this.")
    return ClaimResult(verdict=Verdict.UNSUPPORTED, reasons=reasons, **base)


# --------------------------------------------------------------------------- #
# Omissions (required facts the answer did not mention)
# --------------------------------------------------------------------------- #

def find_omissions(index: ReferenceIndex, answer_sentences: list[str], question: str | None,
                   cfg: Config) -> list[Omission]:
    answer_terms: set[str] = set().union(*(content_terms(s) for s in answer_sentences)) if answer_sentences else set()
    answer_q = [q for s in answer_sentences for q in extract_quantities(s)]
    topic_terms = content_terms(question) if question else answer_terms
    min_idf, min_shared = (1.5, 1) if question else (3.0, 2)

    out: list[tuple[float, Omission]] = []
    for s, terms, quants in zip(index.sentences, index.terms, index.quantities):
        restrictive = bool(_RESTRICTIVE.search(s.text)) or has_negation(s.text)
        signal = restrictive or bool(quants) or bool(_SIGNAL.search(s.text))
        if not signal or not terms:
            continue
        shared = (terms & topic_terms) - _GENERIC
        relevance = sum(index.idf(t) for t in shared)
        if len(shared) < min_shared or relevance < min_idf:
            continue  # not about what was asked / answered
        fact_surf = surface_map(s.text)
        covered_terms = index.coverage(terms, answer_terms) >= cfg.omission_coverage
        covered_q = all(any(a.unit == q.unit and a.lo <= q.hi and q.lo <= a.hi for a in answer_q) for q in quants)
        if covered_terms and covered_q:
            continue
        out.append((relevance, Omission(
            fact=s.text, section=s.section, sentence_id=s.id,
            severity="high" if (restrictive or quants) else "low",
            missing_terms=[fact_surf.get(t, t) for t in index.missing(terms, answer_terms)[:6]],
        )))
    out.sort(key=lambda ro: (ro[1].severity != "high", -ro[0], ro[1].sentence_id))
    return [o for _, o in out[:cfg.max_omissions]]


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

def check(reference: str, answer: str, question: str | None = None, config: Config | None = None) -> Report:
    """Check which parts of `answer` are supported by `reference`."""
    cfg = config or Config()
    if not reference.strip():
        raise ValueError("reference text is empty")
    if not answer.strip():
        raise ValueError("answer text is empty")
    if len(reference) > cfg.max_input_chars or len(answer) > cfg.max_input_chars:
        raise ValueError(f"input exceeds {cfg.max_input_chars} characters")

    index = ReferenceIndex(reference)
    answer_sentences = split_sentences(answer)
    claims: list[ClaimResult] = []
    for sentence in answer_sentences:
        for part in split_claims(sentence):
            claims.append(verify_claim(len(claims) + 1, part, index, cfg))

    omissions = find_omissions(index, answer_sentences, question, cfg)
    return Report(summary=_summarise(claims, omissions, cfg), claims=claims, omissions=omissions)


def _summarise(claims: list[ClaimResult], omissions: list[Omission], cfg: Config) -> Summary:
    c = Counter(r.verdict for r in claims)
    checked = sum(v for k, v in c.items() if k is not Verdict.NOT_A_CLAIM)
    score = 1.0 if checked == 0 else (c[Verdict.SUPPORTED] + 0.5 * c[Verdict.PARTIAL]) / checked
    off_topic_answer = checked > 0 and c[Verdict.OFF_TOPIC] / checked >= 0.5

    if c[Verdict.CONTRADICTED] or c[Verdict.UNSUPPORTED] or c[Verdict.OFF_TOPIC]:
        overall = Overall.FAIL
    elif c[Verdict.PARTIAL] or (cfg.omissions_affect_verdict and any(o.severity == "high" for o in omissions)):
        overall = Overall.REVIEW
    else:
        overall = Overall.PASS
    return Summary(
        claims_checked=checked, supported=c[Verdict.SUPPORTED], partial=c[Verdict.PARTIAL],
        unsupported=c[Verdict.UNSUPPORTED], contradicted=c[Verdict.CONTRADICTED],
        off_topic=c[Verdict.OFF_TOPIC], skipped=c[Verdict.NOT_A_CLAIM],
        grounding_score=round(score, 2), overall=overall, off_topic_answer=off_topic_answer,
    )
