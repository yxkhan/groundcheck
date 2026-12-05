"""Deterministic text helpers: sentence splitting, normalisation, quantities.

Everything here is pure and dependency-free so behaviour is easy to reason about
and to unit-test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# --------------------------------------------------------------------------- #
# Sentence splitting
# --------------------------------------------------------------------------- #

_ABBREVIATIONS = ("e.g.", "i.e.", "etc.", "approx.", "no.", "vs.", "mr.", "mrs.", "ms.", "dr.", "inc.", "st.")
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*(.*?)\s*#*\s*$")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9$])")


@dataclass(frozen=True)
class Sentence:
    id: int
    text: str
    section: str = ""


def _protect(text: str) -> str:
    for abbr in _ABBREVIATIONS:
        text = re.sub(re.escape(abbr), abbr.replace(".", "\u2024"), text, flags=re.IGNORECASE)
    return text


def _unprotect(text: str) -> str:
    return text.replace("\u2024", ".")


def split_sentences(text: str) -> list[str]:
    """Split free text into sentences (bullets and line breaks are boundaries)."""
    out: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        line = _BULLET.sub("", line).strip()
        if not line:
            continue
        for piece in _SENTENCE_END.split(_protect(line)):
            piece = _unprotect(piece).strip()
            if piece:
                out.append(piece)
    return out


def split_document(text: str) -> list[Sentence]:
    """Split a reference document into sentences tagged with their section heading."""
    sentences: list[Sentence] = []
    section = ""
    for line in text.replace("\r\n", "\n").split("\n"):
        m = _HEADING.match(line)
        if m:
            section = m.group(1).strip()
            continue
        for s in split_sentences(line):
            sentences.append(Sentence(id=len(sentences), text=s, section=section))
    return sentences


# Clause splitting for claims: ';' and ', but' / ', and <subject>' start new claims.
_CLAUSE_SPLIT = re.compile(
    r";\s+|,?\s+but\s+|,?\s+and\s+(?=(?:you|we|they|it|customers?|the|your|our|this|these|those|refunds?|returns?|orders?)\b)",
    flags=re.IGNORECASE,
)


def split_claims(sentence: str) -> list[str]:
    parts = [p.strip(" ,") for p in _CLAUSE_SPLIT.split(sentence) if p and p.strip(" ,")]
    # Re-attach fragments too short to stand alone (e.g. "but only", "and so").
    merged: list[str] = []
    for p in parts:
        if merged and len(p.split()) < 3:
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged or [sentence]


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #

STOPWORDS = frozenset(
    """
    a an the and or of to in on at by for from with as is are was were be been being am
    this that these those it its it's they them their we us our you your i me my he she his her
    can could may might will would shall should do does did done has have had having
    if then than so such also just only very really too etc please kindly simply easily
    there here which who whom whose what when where why how any all each every some
    thanks thank hello hi dear sure glad happy help hope let know
    about into onto per via
    not no never non nor cannot without unable none neither nothing
    """.split()
)

NEGATIONS = frozenset(
    "not no never non nor cannot without unable none neither nothing ineligible unavailable".split()
)

# Canonical forms so trivial paraphrases still match. Applied before stemming.
SYNONYMS = {
    "reimbursement": "refund", "reimbursed": "refund", "reimburse": "refund", "reimburses": "refund",
    "bought": "purchase", "buy": "purchase", "purchased": "purchase", "purchases": "purchase",
    "product": "item", "products": "item", "merchandise": "item", "goods": "item",
    "send": "ship", "sends": "ship", "sent": "ship", "deliver": "ship", "delivers": "ship", "delivered": "ship",
    "postage": "shipping",
    "unopened": "unused", "unworn": "unused",
    "packaging": "package", "box": "package",
    "charge": "fee", "charges": "fee", "cost": "fee", "costs": "fee",
    "customer": "customer", "customers": "customer", "buyer": "customer", "buyers": "customer",
    "money": "refund",
    "damaged": "defective", "faulty": "defective", "broken": "defective",
    "payment": "payment", "card": "card",
    "return": "return", "returns": "return", "returned": "return", "returning": "return",
}

# Pairs whose presence on opposite sides of a near-match signals a contradiction.
ANTONYM_PAIRS = [
    ("before", "after"), ("within", "after"), ("increase", "decrease"),
    ("free", "paid"), ("allowed", "prohibited"), ("allow", "prohibit"), ("allowed", "forbidden"),
    ("include", "exclude"), ("included", "excluded"), ("eligible", "ineligible"),
    ("always", "never"), ("refundable", "nonrefundable"), ("full", "partial"),
    ("required", "optional"), ("mandatory", "optional"), ("available", "unavailable"),
    ("accept", "reject"), ("accepted", "rejected"), ("approve", "deny"),
    ("over", "under"), ("above", "below"), ("more", "fewer"), ("minimum", "maximum"),
    ("used", "unused"), ("opened", "unopened"), ("used", "unopened"), ("new", "used"),
]
# Attribute-style opposites that are safe to test against any sentence sharing a topic term.
# Position/time words (before/after, within/after, more/fewer ...) only fire against closely related sentences.
ANTONYM_PAIRS_LOOSE = [
    ("used", "unused"), ("opened", "unopened"), ("used", "unopened"),
    ("over", "under"), ("above", "below"), ("allowed", "prohibited"), ("allowed", "forbidden"),
    ("eligible", "ineligible"), ("include", "exclude"), ("included", "excluded"),
]

SCOPE_WIDENERS = frozenset("all any every always anyone anything regardless everything everyone".split())
SCOPE_LIMITERS = frozenset("only except unless excluding exclude excludes excluded excluding".split())

_TOKEN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://[^\s]+|[a-z0-9]+")


def stem(word: str) -> str:
    """Very small suffix stripper; deliberately conservative and deterministic."""
    w = SYNONYMS.get(word, word)
    if w.isdigit() or "@" in w or w.startswith("http") or len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    for suf in ("able", "ing", "ed", "es", "s", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "aeiouls":
        w = w[:-1]  # shipp -> ship
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def normalise(text: str) -> str:
    text = text.lower().replace("\u2019", "'").replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"\bcannot\b", "can not", text)
    text = re.sub(r"\bwon't\b", "will not", text)
    text = re.sub(r"\bcan't\b", "can not", text)
    text = re.sub(r"n't\b", " not", text)
    return text


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(normalise(text))


def negation_count(text: str) -> int:
    return sum(1 for t in tokens(text) if t in NEGATIONS)


def has_negation(text: str) -> bool:
    return negation_count(text) % 2 == 1


def content_terms(text: str) -> set[str]:
    """Stemmed content words: no stopwords, no pure numbers (those are quantities)."""
    out: set[str] = set()
    for t in tokens(_strip_quantities(text)):
        if t in STOPWORDS or t.isdigit():
            continue
        out.add(stem(t))
    return out


def surface_map(text: str) -> dict[str, str]:
    """stem -> a readable word from `text`, so messages show 'express' rather than 'expres'."""
    out: dict[str, str] = {}
    for t in tokens(_strip_quantities(text)):
        if t not in STOPWORDS and not t.isdigit():
            out.setdefault(stem(t), t)
    return out


def raw_words(text: str) -> set[str]:
    return set(tokens(text))


# --------------------------------------------------------------------------- #
# Quantities  (number + unit, with ranges)
# --------------------------------------------------------------------------- #

_NUM_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90,
}
_UNIT_AHEAD = r"(?=[\s-]*(?:business |working |calendar )?(?:days?|weeks?|hours?|hrs?|months?|years?|percent|%))"
_NUM_WORD_RE = re.compile(r"\b(" + "|".join(_NUM_WORDS) + r")\b" + _UNIT_AHEAD)

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_QUANTITY = re.compile(
    rf"(?P<cur>[$€£₹])?\s?(?P<lo>{_NUM})"
    rf"(?:\s*(?:to|-|\u2013)\s*(?P<hi>{_NUM}))?"
    r"(?:[\s-]*(?P<unit>%|percent|per cent|business days?|working days?|calendar days?|days?|hours?|hrs?|"
    r"weeks?|months?|years?|usd|dollars?|eur|inr|rupees?)(?![a-z]))?",
)
_CURRENCY = {"$": "usd", "€": "eur", "£": "gbp", "₹": "inr"}


@dataclass(frozen=True)
class Quantity:
    lo: float
    hi: float
    unit: str  # "", "day", "business_day", "hour", "month", "year", "percent", "usd", ...
    raw: str

    def contains(self, other: "Quantity") -> bool:
        """True when `other` (a claim) lies inside this (evidence) quantity."""
        return self.unit == other.unit and self.lo <= other.lo and other.hi <= self.hi

    def __str__(self) -> str:
        return self.raw


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _unit(raw: str | None) -> str:
    if not raw:
        return ""
    raw = raw.lower()
    if raw in ("%", "percent", "per cent"):
        return "percent"
    if raw.startswith(("business", "working")):
        return "business_day"
    if raw.startswith(("day", "calendar")):
        return "day"
    if raw.startswith(("hour", "hr")):
        return "hour"
    if raw.startswith("week"):
        return "week"
    if raw.startswith("month"):
        return "month"
    if raw.startswith("year"):
        return "year"
    if raw in ("usd", "dollar", "dollars"):
        return "usd"
    if raw.startswith("rupee"):
        return "inr"
    return raw


def extract_quantities(text: str) -> list[Quantity]:
    text = normalise(text)
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://\S+", " ", text)
    text = _NUM_WORD_RE.sub(lambda m: str(_NUM_WORDS[m.group(1)]), text)
    found: list[Quantity] = []
    for m in _QUANTITY.finditer(text):
        lo = _num(m.group("lo"))
        hi = _num(m.group("hi")) if m.group("hi") else lo
        unit = _CURRENCY.get(m.group("cur") or "", "") or _unit(m.group("unit"))
        if unit == "week":  # normalise weeks to days so "2 weeks" == "14 days"
            lo, hi, unit = lo * 7, hi * 7, "day"
        found.append(Quantity(lo=lo, hi=hi, unit=unit, raw=m.group(0).strip()))
    return found


def _strip_quantities(text: str) -> str:
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://\S+", lambda m: m.group(0), text)
    # Replace quantities (including their unit word) so they are not double-counted as terms,
    # but keep the unit noun when it is a plain word like "days" (it still carries topic).
    def repl(m: re.Match) -> str:
        return " " + (m.group("unit") or "") + " " if m.group("unit") and not m.group("cur") else " "
    return _QUANTITY.sub(repl, normalise(_NUM_WORD_RE.sub(lambda m: str(_NUM_WORDS[m.group(1)]), normalise(text))))
