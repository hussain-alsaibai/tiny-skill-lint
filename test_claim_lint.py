"""E020: a claimed effect needs a named measurement -- and nothing else fires.

The rule exists because three of the top skill repos in the 2026-12-01 GitHub
window put a percentage in their `description` ("-80% AI tells", "turns -34%,
quota -31%") while only one of them shipped the measurement. A linter cannot
check the number. It can check whether a reader could.

Both directions are asserted here, because the failure mode of a linter like
this is over-reach: a rule that fires on "zero dependencies" or "Python 3.8+"
is switched off in a day, and so is the real finding behind it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from claim_lint import scan_claim

ROOT = Path(__file__).parent


def doc(description: str, body: str = "Body.", extra_front: str = "") -> str:
    return f"---\nname: x\ndescription: {description}\n{extra_front}---\n\n{body}\n"


# ---------------------------------------------------------------- must fire
def test_percent_with_faster_and_no_measurement_fires():
    out = scan_claim(doc("Turn any API into an MCP server 34% faster"))
    assert [f.code for f in out] == ["E020"]


def test_reduction_claim_on_a_clean_body_still_fires():
    """The body is well-formed and says nothing false. That is the point."""
    body = "## Usage\n\nRun `tool --write`. It writes one file per report."
    out = scan_claim(doc("Removes 80% of the AI tells from your text", body))
    assert [f.code for f in out] == ["E020"]


def test_claim_reported_at_the_description_line():
    text = doc("Cuts token spend by 41%")
    finding = scan_claim(text)[0]
    assert finding.line == 3
    assert "41%" in finding.message


# ------------------------------------------------------------- must not fire
@pytest.mark.parametrize("desc", [
    "Zero-dependency input validation. 247K val/s.",          # a rate, no effect word
    "Python 3.8+ single file, 12 KB, MIT licensed",          # sizes and licences
    "Works 100% offline with no network calls",              # completeness, not effect
    "Validates 80% of the cases Pydantic does",              # coverage, no effect word
    "MCP server scaffolding",                                # no number at all
])
def test_facts_about_a_library_are_not_claims_about_an_effect(desc):
    assert scan_claim(doc(desc)) == []


@pytest.mark.parametrize("body", [
    "## Benchmark\n\nMedian 53 tok/s over 200 runs on an Arc B390.",
    "Two runs per arm, measured on an RTX 3090 at 4 bpw.",
    "## Results\n\nbefore -> after: 43.6 -> 53 tok/s",
])
def test_a_named_measurement_silences_the_rule(body):
    assert scan_claim(doc("Serves 34% faster than the default", body)) == []


def test_a_benchmark_frontmatter_key_is_enough():
    text = doc("Serves 34% faster", extra_front="benchmark: bench/serve.py\n")
    assert scan_claim(text) == []


def test_no_frontmatter_is_not_a_finding():
    assert scan_claim("# Just a readme\n\n34% faster than before.\n") == []


# ------------------------------------------------------- the rule is narrow
def test_flipping_one_word_back_turns_the_finding_on_again():
    """Control: the SAME document passes until 'slower' becomes a claim.

    This is the over-correction guard. A rule that stops firing entirely after
    a tweak would pass every "must not fire" case above.
    """
    measured = "## Benchmark\n\n43.6 -> 53 tok/s, 200 runs."
    assert scan_claim(doc("Reads 12% faster", measured)) == []
    assert scan_claim(doc("Reads 12% cheaper", measured)) == []
    # and with the evidence removed, the same sentence fires
    assert scan_claim(doc("Reads 12% faster")) != []


def test_cli_flag_reaches_the_rule(tmp_path):
    skill = tmp_path / "skills" / "fast"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        doc("Turns any repo into docs 60% faster using fewer tokens"),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, "-m", "tiny_skill_lint", str(skill), "--claims", "--format=json"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert "E020" in proc.stdout, proc.stdout + proc.stderr
    # without the flag the same file has no E020
    proc2 = subprocess.run(
        [sys.executable, "-m", "tiny_skill_lint", str(skill), "--format=json"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert "E020" not in proc2.stdout
