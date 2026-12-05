# Groundcheck

A support team's AI assistant answers customers from a policy document, and sometimes it adds things
the policy never says. **Groundcheck takes the policy and the answer and tells you, claim by claim,
what the policy supports and what it doesn't.**

No model, no network, no API key, no dependencies (Python 3.10+ standard library only). The same input
always gives the same output, and every verdict comes with the policy sentence that produced it.

## Run it

```bash
python3 -m groundcheck demo                  # one command: runs 8 example cases and checks the verdicts
python3 -m unittest discover -s tests -v     # the tests (also: make test)
python3 -m groundcheck serve                 # local web UI at http://127.0.0.1:8000
```

Check your own text:

```bash
python3 -m groundcheck check -r policy.md -a answer.txt -q "Can I return a sale item?"
python3 -m groundcheck check -r policy.md --answer-text "Refunds take 10 days." --format json
```

The exit code is `1` when the verdict is `FAIL` (handy as a CI or release gate), `0` otherwise, and `2` for
bad input. Use `--exit-zero` to always get `0`.

Python API:

```python
from groundcheck import check

report = check(reference_text, answer_text, question="optional")
report.summary.overall          # PASS | REVIEW | FAIL
for claim in report.claims:
    print(claim.verdict, claim.text, claim.evidence.text if claim.evidence else "")
```

## What it returns

For each claim in the answer, one verdict:

| Verdict | Meaning |
|---|---|
| `SUPPORTED` | the reference states it |
| `PARTIAL` | partly backed, but contains something the reference does not (an invented figure, or terms the policy uses somewhere else) |
| `UNSUPPORTED` | related to the policy's topic, but the reference never says it |
| `CONTRADICTED` | the reference says something incompatible (different number, opposite polarity, opposite term) |
| `OFF_TOPIC` | nothing in the reference relates to it |
| `NOT_A_CLAIM` | greeting, question, filler |

Plus a summary (`PASS` / `REVIEW` / `FAIL` and a grounding score) and an advisory list of **omissions**:
facts in the reference (numbers, restrictions, exceptions) that are relevant to the question but that the
answer left out.

Overall verdict: `FAIL` if any claim is contradicted, unsupported or off-topic; `REVIEW` if some are only
partial; otherwise `PASS`. Omissions are advisory by default; `--strict-omissions` turns a missed important
fact into `REVIEW`.

## How it works

`groundcheck/checker.py` holds the idea:

1. **Split** the answer into claims (sentences, then `;`, `, but` and `, and <subject>` clauses) and the
   reference into sentences tagged with their section heading.
2. **Match** each claim to the reference sentence that covers the most of its content words, weighted by
   IDF so rare words (*express*, *prepaid*) outweigh common ones (*item*, *return*). Light stemming and a
   small synonym table absorb trivial paraphrase.
3. **Apply rules on top of the match**, each producing a stated reason:
   - **Quantities.** Numbers are parsed with units and ranges (`3 to 5 business days`, `$7`, `two weeks`
     = 14 days). A claimed figure must lie inside what the *backing sentence* says. A figure that merely
     exists elsewhere in the document does not vouch for the claim.
   - **Polarity.** A negation mismatch against a closely matching sentence (`can be refunded` vs `non-refundable`).
   - **Opposites.** `used`/`unused`, `over`/`under`, `after`/`within`.
   - **Misplaced terms.** *"Express shipping is free over $75"* uses words that all exist in the policy,
     but never in the same sentence, so it is capped at `PARTIAL`.
   - **Scope.** `all/any/always` against `only/except/unless`.
4. **Omissions.** Policy sentences with numbers or restrictions that are relevant to the question (or to
   the answer's topic) but whose content the answer does not cover.

All thresholds live in `Config` (`groundcheck/models.py`).

### Layout

```
groundcheck/
  text.py         sentence and claim splitting, tokens, stemming, number+unit parsing
  checker.py      matching, rules, omissions, summary
  models.py       Config, Verdict, Report dataclasses
  cases.py        loads examples/cases.json and checks expectations (used by `demo` and the tests)
  cli.py          check | demo | serve
  server.py       stdlib HTTP server, POST /api/check
  web/index.html  the local UI
  examples/       acme_policy.md + cases.json (8 cases I wrote)
tests/            unit tests, golden tests, CLI and server tests
```

## The example cases (`groundcheck/examples/cases.json`)

| Case | Shape | Expected |
|---|---|---|
| `supported` | every claim is in the policy | PASS |
| `unsupported` | fluent, invented warranty and response-time claims | FAIL |
| `in_between` | one grounded claim, one with a made-up refund time | REVIEW |
| `invented_extras` | grounded opening, then a prepaid label and a 10% bonus | FAIL |
| `contradicts_number` | wrong refund time; sale items "returnable" | FAIL |
| `contradicts_polarity` | gift cards "can be refunded" | FAIL |
| `off_topic` | company trivia | FAIL |
| `omission` | all true, but skips "must be unused" and "sale items are final" | PASS, with omissions listed |

`demo` compares each case against its documented expectation, so it doubles as a regression test.

## Where it gets things wrong

It is lexical: it does not know what words *mean*, so it fails in predictable ways. The first two are
pinned in `tests/test_checker.py::KnownLimitations`, so a change in behaviour is noticed.

- **Over-generalisation slips through.** *"Return shipping is free for all items"* is marked `SUPPORTED`.
  The policy says free for *defective* items, and the limiting words sit in a different sentence from
  "all". This is a false negative, the dangerous direction.
- **Loose paraphrase is under-credited.** *"You'll get your money back in 5 business days"* is only
  `PARTIAL`, because "money back" is not wording the policy uses. The synonym table is tiny.
- **Cross-sentence claims** (a conclusion that needs two policy sentences) are not combined by default,
  because a two-sentence window also lets unrelated sentences "agree" with each other. `--windows` enables
  it at that cost.
- **Polarity is word-level.** Negation in an unrelated clause of the matched sentence can cause a false
  `CONTRADICTED`, and double negatives are not understood.
- **Units are exact.** `30 days` vs `1 month`, or `5 business days` vs `7 days`, count as different units,
  giving `PARTIAL` rather than a verdict on whether they agree. Only weeks are converted to days.
- **No pronoun resolution** ("It takes 5 days" is not tied back to its subject), and clause splitting is
  heuristic.
- **English only, tuned on one policy and eight cases.** Treat the thresholds as a starting point and
  re-tune on labelled data from your own domain before relying on the verdicts.

## What I would change next

The rules are only as good as the evaluation set behind them. First I would build a larger labelled set of
(policy, answer, claim, verdict) rows from real transcripts, report precision and recall per verdict, and
tune thresholds against it. Then I would add an optional NLI model as a second opinion on the claims the
rules mark `PARTIAL` or `UNSUPPORTED`, keeping this deterministic checker as the fast first pass.
