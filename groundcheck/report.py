"""Plain-text rendering of a Report for the terminal."""

from __future__ import annotations

import textwrap

from .models import Report, Verdict

_COLORS = {
    Verdict.SUPPORTED: "32", Verdict.PARTIAL: "33", Verdict.UNSUPPORTED: "31",
    Verdict.CONTRADICTED: "1;31", Verdict.OFF_TOPIC: "35", Verdict.NOT_A_CLAIM: "90",
}
_ICON = {
    Verdict.SUPPORTED: "[ok]", Verdict.PARTIAL: "[~~]", Verdict.UNSUPPORTED: "[??]",
    Verdict.CONTRADICTED: "[xx]", Verdict.OFF_TOPIC: "[--]", Verdict.NOT_A_CLAIM: "[  ]",
}


def render_text(report: Report, color: bool = False, width: int = 100) -> str:
    def paint(code: str, s: str) -> str:
        return f"\033[{code}m{s}\033[0m" if color else s

    def wrap(s: str, indent: str) -> str:
        return textwrap.fill(s, width=width, initial_indent=indent, subsequent_indent=indent)

    s = report.summary
    lines = [
        f"{paint('1', s.overall.value)}   grounding score {s.grounding_score:.2f}   "
        f"({s.supported} supported, {s.partial} partial, {s.unsupported} unsupported, "
        f"{s.contradicted} contradicted, {s.off_topic} off-topic, {s.skipped} skipped)",
        "",
    ]
    for c in report.claims:
        tag = paint(_COLORS[c.verdict], f"{_ICON[c.verdict]} {c.verdict.value:<12}")
        lines.append(f"{tag} {c.text}")
        if c.verdict is Verdict.NOT_A_CLAIM:
            continue
        for r in c.reasons:
            if r != "Stated in the reference.":
                lines.append(wrap(f"- {r}", "      "))
        if c.evidence and c.verdict is not Verdict.OFF_TOPIC:
            where = f" ({c.evidence.section})" if c.evidence.section else ""
            label = {Verdict.SUPPORTED: "backed by", Verdict.PARTIAL: "closest match",
                     Verdict.CONTRADICTED: "reference says", Verdict.UNSUPPORTED: "closest match"}[c.verdict]
            lines.append(wrap(f"{label}{where}: \"{c.evidence.text}\"", "      "))
        lines.append("")
    if report.omissions:
        lines.append(paint("1", "Left out of the answer (advisory)"))
        for o in report.omissions:
            lines.append(wrap(f"- [{o.severity}] {o.fact}", "  "))
    return "\n".join(lines).rstrip() + "\n"
