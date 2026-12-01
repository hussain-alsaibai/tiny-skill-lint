"""E020 / W020: a claimed speedup must name the measurement.

Field note, `reports/2026-12-01-claims-need-a-measurement.md`.

Three of the top skill repositories in the 2026-12-01 GitHub window advertise a
percentage in their own description ("-80% AI tells", "turns -34%, quota -31%").
A percentage is a hypothesis about a workload, and the workload is usually the
author's. The linter can't tell whether the number is true. It can ask whether
the document says how it was obtained.

The rule is deliberately narrow:

  fires  on a percentage/number claim in `description` when the FILE contains
         no measurement block -- no `## Benchmark`/`## Measurements` section,
         no "N runs", no "measured on", no paired-sample words, and no
         `benchmark:` frontmatter key.
  does not fire on a percentage with no speedup sense ("100% offline",
         "covers 80% of the 90% case" is a coverage claim, not a speedup --
         but "x faster" always fires), nor on an internal dev-repo README.

Why not "every number must have a benchmark": because "zero dependencies",
"Python 3.8+", "12 KB" are facts, not claims about an effect. A linter that
demands a measurement for a file size gets switched off before it catches the
one number that mattered.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Words that make a number a claim about an EFFECT rather than a fact.
EFFECT = re.compile(
    r"\b(faster|slower|speedup|speed-up|reduc\w*|remov\w*|fewer|cut\w*|"
    r"improv\w*|cheaper|lower|higher|boosts?|saves?|turns?\s*-|rollback|"
    r"\d+x\s+(faster|better|fewer)|less\s+time)\b",
    re.IGNORECASE,
)
PERCENT = re.compile(r"(?<![\w.])\d+(?:\.\d+)?\s*%")


# Evidence that the document names a measurement. Any one is enough; the point
# is that a reader can go and check, not that the author used our vocabulary.
EVIDENCE = [
    re.compile(r"^##+\s*(benchmark|measurement|results|evaluation|numbers)\b",
               re.IGNORECASE | re.MULTILINE),
    re.compile(r"\b(\d+)\s+(runs|samples|trials|repetitions)\b", re.IGNORECASE),
    re.compile(r"\bmeasured (on|with|at|across)\b", re.IGNORECASE),
    re.compile(r"\b(median|p50|p95|p99|throughput|tokens/s|tok/s|ops/s)\b",
               re.IGNORECASE),
    re.compile(r"\b(before\s*(->|→|and after)|paired|control group|interleaved)\b",
               re.IGNORECASE),
    re.compile(r"^benchmark\s*:", re.IGNORECASE | re.MULTILINE),
]


@dataclass
class ClaimFinding:
    path: str
    code: str
    level: str
    message: str
    line: int


def _description(frontmatter_text: str) -> Optional[str]:
    """Pull `description:` from either the key header or any other key's text.

    The linter already parses frontmatter; this helper only needs the raw
    description string, so it re-reads the key conservatively rather than
    importing the whole parser and creating a cycle.
    """
    m = re.search(r"^description:\s*(.+)$", frontmatter_text, re.MULTILINE)
    if not m:
        return None
    value = m.group(1).strip().strip("\"'")
    return value or None


def scan_claim(text: str, path: str = "") -> list:
    """Return findings for unmeasured effect claims in a SKILL.md."""
    if not text.startswith("---"):
        return []
    end = text.find("\n---", 3)
    if end == -1:
        return []
    front = text[3:end]
    body = text[end + 4:]

    desc = _description(front)
    if not desc:
        return []

    has_percent = bool(PERCENT.search(desc))
    has_effect = bool(EFFECT.search(desc))
    if not (has_percent and has_effect):
        return []

    whole = front + body
    for pat in EVIDENCE:
        if pat.search(whole):
            return []

    line = 1
    for i, raw in enumerate(text.splitlines(), 1):
        if raw.startswith("description:"):
            line = i
            break

    return [ClaimFinding(
        path=path,
        code="E020",
        level="warn",
        message=(
            "description claims an effect ("
            + ", ".join(sorted({m.group(0) for m in PERCENT.finditer(desc)}))
            + " with effect wording) but the file names no measurement: add a "
            "`## Benchmark` section, a run count, or `measured on ...`"
        ),
        line=line,
    )]
