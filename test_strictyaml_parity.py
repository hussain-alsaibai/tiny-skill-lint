"""Differential test: our linter must agree with the official validator.

The Agent Skills reference validator (`skills-ref validate`) parses
frontmatter with strictyaml, a restricted YAML subset. Our linter has to
agree with it on the same file. A linter that says "valid" about a file
the reference validator rejects is worse than no linter, because it gives
false assurance.

This module is the differential harness. It builds a corpus of frontmatter
fixtures, runs both the official validator and our own strict-YAML check
over them, and asserts the verdicts match.

It skips -- rather than fails -- when `skills-ref` is not installed, so
the package's own test suite still runs on a machine that has only the
runtime dependency (which is none at all). CI installs the dev extra; if
skills-ref is there, the parity test runs for real.

To run it with the reference validator present:

    uv run --with skills-ref python -m pytest test_strictyaml_parity.py -v

Each fixture records what the reference validator does, so the corpus is
a transcript of measured behaviour rather than a guess. The full rule
table is in docs/strictyaml-rules.md.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest

import tiny_skill_lint as L

# Fixtures: (label, frontmatter, expect_official_ok)
#
# expect_official_ok is what `skills-ref validate` actually returned when
# the corpus was built. Each row was confirmed against the real validator.
CORPUS = [
    # --- plain, valid ---
    ("minimal", "name: t\ndescription: A short description.\n", True),
    ("with_license", "name: t\ndescription: d\nlicense: MIT\n", True),
    ("with_compat", "name: t\ndescription: d\ncompatibility: Python 3.8+\n", True),
    ("with_allowed_tools", "name: t\ndescription: d\nallowed-tools: read write\n", True),
    ("block_metadata", "name: t\ndescription: d\nmetadata:\n  author: someone\n", True),
    ("block_metadata_two", "name: t\ndescription: d\nmetadata:\n  author: a\n  version: b\n", True),
    ("nested_metadata", "name: t\ndescription: d\nmetadata:\n  a:\n    b: c\n", True),
    ("numeric_metadata", "name: t\ndescription: d\nmetadata:\n  count: 3\n", True),
    ("bool_metadata", "name: t\ndescription: d\nmetadata:\n  enabled: true\n", True),
    ("null_metadata", "name: t\ndescription: d\nmetadata:\n  a: null\n", True),
    ("tilde_metadata", "name: t\ndescription: d\nmetadata:\n  a: ~\n", True),
    ("block_sequence", "name: t\ndescription: d\ntags:\n  - a\n  - b\n", True),
    ("quoted_value", 'name: t\ndescription: "quoted"\n', True),
    ("single_quoted", "name: t\ndescription: 'quoted'\n", True),
    ("quoted_with_colon", 'name: t\ndescription: "a: b"\n', True),
    ("colon_no_space", "name: t\ndescription: a:b\n", True),
    ("hyphen_mid_value", "name: t\ndescription: a - b\n", True),
    ("hyphen_no_space", "name: t\ndescription: a -b\n", True),
    ("comma_value", "name: t\ndescription: a, b\n", True),
    ("hash_mid_value", "name: t\ndescription: a#b\n", True),
    ("hash_comment", "name: t\ndescription: a # b\n", True),
    ("percent_value", "name: t\ndescription: 50%\n", True),
    ("bang_value", "name: t\ndescription: hello!\n", True),
    ("question_value", "name: t\ndescription: what?\n", True),
    ("amp_mid_value", "name: t\ndescription: a & b\n", True),
    ("pipe_value", "name: t\ndescription: a | b\n", True),
    ("gt_value", "name: t\ndescription: a > b\n", True),
    ("double_quote_inside_single", "name: t\ndescription: 'a\"b'\n", True),
    ("single_quote_inside_double", "name: t\ndescription: \"it's\"\n", True),
    ("unicode_value", 'name: t\ndescription: "héllo 🦞"\n', True),
    ("blank_line_in_map", "name: t\ndescription: d\nmetadata:\n  a: 1\n\n  b: 2\n", True),
    ("quoted_key", '"name": t\ndescription: d\n', True),
    ("space_before_value", "name: t\ndescription:    val\n", True),

    # --- flow style: rejected by strictyaml ---
    ("flow_sequence", "name: t\ndescription: d\ntags: [a, b]\n", False),
    ("flow_sequence_quoted", 'name: t\ndescription: d\ntags: ["a", "b"]\n', False),
    ("flow_mapping", 'name: t\ndescription: d\nmetadata: {"a": "b"}\n', False),
    ("empty_flow_mapping", "name: t\ndescription: d\nmetadata: {}\n", False),
    ("empty_flow_sequence", "name: t\ndescription: d\ntags: []\n", False),
    ("flow_nested_in_block", "name: t\ndescription: d\nmetadata:\n  a: [x, y]\n", False),
    ("flow_in_block_sequence", "name: t\ndescription: d\ntags:\n  - [x]\n", False),

    # --- anchors, tags, aliases ---
    ("anchor", "name: t\ndescription: &a hello\n", False),
    ("tag", "name: t\ndescription: !!str hello\n", False),
    ("alias", "name: t\ndescription: *a\n", False),

    # --- plain scalars that look like YAML structures ---
    ("colon_in_value", "name: t\ndescription: a: b\n", False),
    ("colon_space_before", "name: t\ndescription: a : b\n", False),
    ("colon_at_end", "name: t\ndescription: a:\n", False),
    ("no_space_after_colon", "name:t\ndescription: d\n", False),
    ("dash_value", "name: t\ndescription: - x\n", False),
    ("dash_only", "name: t\ndescription: -\n", False),
    ("brace_start", "name: t\ndescription: {a}\n", False),
    ("bracket_start", "name: t\ndescription: [a]\n", False),
    ("at_start", "name: t\ndescription: @home\n", False),
    ("backtick_start", "name: t\ndescription: `code`\n", False),
    ("comma_only", "name: t\ndescription: ,\n", False),

    # --- quoting problems ---
    ("unterminated_double", 'name: t\ndescription: "abc\n', False),
    ("unterminated_single", "name: t\ndescription: 'abc\n", False),

    # --- tabs ---
    ("tab_indent", "name: t\ndescription: d\nmetadata:\n\ta: b\n", False),
    ("tab_after_colon", "name: t\ndescription:\tval\n", False),

    # --- duplicate keys ---
    ("duplicate_key", "name: t\ndescription: d\ndescription: e\n", False),
]


def _official_validate(frontmatter: str) -> tuple[bool, list[str]]:
    """Run the official validator on one frontmatter. Returns (ok, errors).

    The official validator checks two independent things: whether the
    frontmatter is parseable YAML (strictyaml) and whether the fields are
    in the spec's allowlist. This harness compares only the YAML verdict,
    so the fixture corpus uses field names the spec allows. A fixture that
    trips the field allowlist is not a YAML disagreement.
    """
    from skills_ref.parser import parse_frontmatter
    from skills_ref.validator import validate

    base = tempfile.mkdtemp(prefix="parity_")
    skill_dir = os.path.join(base, "t")
    os.mkdir(skill_dir)
    try:
        with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\n" + frontmatter + "---\n\nbody\n")
        errors = validate(skill_dir)
        yaml_errors = [e for e in errors if "Invalid YAML" in e or "must be a YAML mapping" in e]
        return (not yaml_errors), [str(e) for e in errors]
    finally:
        shutil.rmtree(base, ignore_errors=True)


class TestStrictYamlParity(unittest.TestCase):
    """Our strict-YAML verdict must equal the official validator's."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            import skills_ref  # noqa: F401
        except ImportError:
            raise unittest.SkipTest(
                "skills-ref is not installed; run with "
                "`uv run --with skills-ref python -m pytest test_strictyaml_parity.py`"
            )

    def test_corpus_matches_the_official_validator(self) -> None:
        """Every fixture: our verdict must equal the validator's verdict."""
        disagreements = []
        for label, frontmatter, expected_ok in CORPUS:
            official_ok, errors = _official_validate(frontmatter)
            our_problems = L.check_strict_yaml(frontmatter)
            our_ok = not our_problems

            # 1. The corpus itself must be accurate.
            if official_ok != expected_ok:
                disagreements.append(
                    "corpus fixture %r: expected official_ok=%s but the "
                    "validator said %s (%s)"
                    % (label, expected_ok, official_ok, "; ".join(errors))
                )
                continue

            # 2. Our verdict must match the validator's.
            if our_ok != official_ok:
                disagreements.append(
                    "fixture %r: the validator says %s but we say %s (%s)"
                    % (
                        label,
                        "valid" if official_ok else "invalid",
                        "valid" if our_ok else "invalid",
                        "; ".join(our_problems) or "no problems found",
                    )
                )

        self.assertEqual(
            disagreements,
            [],
            "our linter and the official validator disagree:\n  "
            + "\n  ".join(disagreements),
        )

    def test_valid_fixtures_produce_no_findings(self) -> None:
        """Sanity: the accepted half of the corpus is actually clean."""
        for label, frontmatter, expected_ok in CORPUS:
            if not expected_ok:
                continue
            problems = L.check_strict_yaml(frontmatter)
            self.assertEqual(
                problems, [], "fixture %r should be clean but we flagged it" % label
            )

    def test_invalid_fixtures_are_all_caught(self) -> None:
        """Sanity: the rejected half of the corpus is actually caught."""
        for label, frontmatter, expected_ok in CORPUS:
            if expected_ok:
                continue
            problems = L.check_strict_yaml(frontmatter)
            self.assertTrue(
                problems, "fixture %r should be flagged but we found nothing" % label
            )

    def test_every_finding_carries_a_line_number(self) -> None:
        """A finding without a line number is not actionable."""
        for label, frontmatter, expected_ok in CORPUS:
            for finding in L.check_strict_yaml(frontmatter):
                self.assertEqual(
                    len(finding), 2, "finding %r is not (line, message)" % (finding,)
                )
                self.assertGreater(finding[0], 0, "line numbers start at 1")
                self.assertTrue(finding[1], "a finding must carry a message")


if __name__ == "__main__":
    unittest.main()
