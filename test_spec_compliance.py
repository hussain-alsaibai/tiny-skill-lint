"""Agent Skills spec-compliance tests.

Source of truth: https://agentskills.io/specification and the official
reference validator (skills-ref) in github.com/agentskills/agentskills.

Every test here pins a defect that was live in tiny-skill-lint until
2026-12-31. The bug class is "our own tooling rejects skills that conform
to the published spec", which makes the tool unusable exactly where it
matters: gating a skill before it ships to a spec-compliant client.

The three defects, in the order a spec-conformant skill hit them:

  1. The YAML parser raised E012 on the indented lines of a `metadata:`
     mapping, so the spec's own example could not be parsed at all.
  2. `compatibility`, `metadata` and `allowed-tools` were rejected with
     E008 as unknown fields.
  3. `version` was *required*, so the minimal two-field skill the spec
     documents first failed with E006.

A fourth defect -- `allowed-tools` not even matching the key pattern --
meant it could never be parsed as a key at all.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tiny_skill_lint as tsl


def make_skill(content, dirname="skill-name"):
    """Write a SKILL.md into a temp dir named `dirname` and return the path.

    The directory name matters: the spec requires `name` to match the
    parent directory, and E019 checks it.
    """
    tmp = tempfile.mkdtemp()
    d = Path(tmp) / dirname
    d.mkdir()
    p = d / "SKILL.md"
    p.write_text(content, encoding="utf-8")
    return p


# The exact frontmatter from the spec's "Example with optional fields".
SPEC_EXAMPLE = """---
name: pdf-processing
description: Extracts text and tables from PDF files, fills PDF forms, and merges multiple PDFs. Use when working with PDF documents or when the user mentions PDFs, forms, or document extraction.
license: Apache-2.0
metadata:
  author: example-org
  version: "1.0"
---

# PDF Processing

Body here.
"""


class TestSpecExampleParses(unittest.TestCase):
    """Defect 1 and 2: the spec's own documented example must lint clean."""

    def test_spec_example_has_no_parse_error(self):
        p = make_skill(SPEC_EXAMPLE, "pdf-processing")
        recs = tsl.lint_file(p)
        self.assertNotIn("E012", [r.code for r in recs])

    def test_spec_example_has_no_unknown_field(self):
        p = make_skill(SPEC_EXAMPLE, "pdf-processing")
        recs = tsl.lint_file(p)
        self.assertNotIn("E008", [r.code for r in recs])

    def test_spec_example_has_no_errors_at_all(self):
        p = make_skill(SPEC_EXAMPLE, "pdf-processing")
        recs = tsl.lint_file(p)
        errors = [r for r in recs if r.level == "error"]
        self.assertEqual(errors, [], "spec example produced errors: %s" % errors)

    def test_metadata_is_parsed_as_a_mapping(self):
        p = make_skill(SPEC_EXAMPLE, "pdf-processing")
        data, _ = tsl._parse_frontmatter(SPEC_EXAMPLE)
        self.assertEqual(data["metadata"], {"author": "example-org", "version": "1.0"})

    def test_metadata_values_are_strings(self):
        p = make_skill(SPEC_EXAMPLE, "pdf-processing")
        data, _ = tsl._parse_frontmatter(SPEC_EXAMPLE)
        self.assertIsInstance(data["metadata"]["author"], str)


class TestMinimalSpecSkill(unittest.TestCase):
    """Defect 3: the spec requires only name + description."""

    MINIMAL = """---
name: minimal-skill
description: Does a small thing. Use when you need the small thing.
---

# Minimal

Body.
"""

    def test_minimal_skill_has_no_errors(self):
        p = make_skill(self.MINIMAL, "minimal-skill")
        recs = tsl.lint_file(p)
        errors = [r for r in recs if r.level == "error"]
        self.assertEqual(errors, [], "minimal spec skill produced errors: %s" % errors)

    def test_minimal_skill_does_not_require_version(self):
        p = make_skill(self.MINIMAL, "minimal-skill")
        recs = tsl.lint_file(p)
        self.assertNotIn("E006", [r.code for r in recs])

    def test_required_keys_are_name_and_description(self):
        self.assertEqual(tsl.REQUIRED_KEYS, {"name", "description"})


class TestSpecFieldsAreAllowed(unittest.TestCase):
    """Defect 2: the six spec fields must all be accepted."""

    def test_all_spec_fields_are_allowed(self):
        for field in ("name", "description", "license", "compatibility", "metadata", "allowed-tools"):
            self.assertIn(field, tsl.ALLOWED_KEYS)

    def test_compatibility_is_not_an_unknown_field(self):
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\ncompatibility: Requires Python 3.14+ and uv\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertNotIn("E008", [r.code for r in recs])

    def test_allowed_tools_is_not_an_unknown_field(self):
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\nallowed-tools: Bash(git:*) Read\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertNotIn("E008", [r.code for r in recs])

    def test_allowed_tools_parses_as_a_key(self):
        # The key pattern rejected hyphens, so `allowed-tools` could not be
        # parsed as a key at all.
        parsed = tsl._parse_simple_yaml("allowed-tools: Bash(git:*) Read")
        self.assertEqual(parsed["allowed-tools"], "Bash(git:*) Read")

    def test_license_is_not_an_unknown_field(self):
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\nlicense: Apache-2.0\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertNotIn("E008", [r.code for r in recs])


class TestSpecLimits(unittest.TestCase):
    """The spec's documented numeric limits are enforced."""

    def test_name_over_64_chars_fires_e021(self):
        long_name = "a" * 65
        p = make_skill(
            "---\nname: %s\ndescription: A test.\n---\n" % long_name, long_name
        )
        recs = tsl.lint_file(p)
        self.assertIn("E021", [r.code for r in recs])

    def test_name_with_consecutive_hyphens_fires_e022(self):
        p = make_skill(
            "---\nname: pdf--processing\ndescription: A test.\n---\n", "pdf--processing"
        )
        recs = tsl.lint_file(p)
        self.assertIn("E022", [r.code for r in recs])

    def test_description_over_1024_chars_fires_e023(self):
        long_desc = "x" * 1025
        p = make_skill(
            "---\nname: skill-name\ndescription: %s\n---\n" % long_desc, "skill-name"
        )
        recs = tsl.lint_file(p)
        self.assertIn("E023", [r.code for r in recs])

    def test_compatibility_over_500_chars_fires_e025(self):
        long_compat = "y" * 501
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\ncompatibility: %s\n---\n" % long_compat,
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertIn("E025", [r.code for r in recs])

    def test_description_at_the_limit_does_not_fire_e023(self):
        desc = "x" * 1024
        p = make_skill(
            "---\nname: skill-name\ndescription: %s\n---\n" % desc, "skill-name"
        )
        recs = tsl.lint_file(p)
        self.assertNotIn("E023", [r.code for r in recs])


class TestSpecFieldTypes(unittest.TestCase):
    """`metadata` is a map; `compatibility` and `allowed-tools` are strings."""

    def test_metadata_must_be_a_mapping(self):
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\nmetadata: not-a-map\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertIn("E026", [r.code for r in recs])

    def test_metadata_scalar_values_are_coerced_to_strings(self):
        # The official validator (skills-ref) parses `count: 3` as the string
        # '3'. We must agree, or the same skill would pass one tool and fail
        # the other -- the exact bug class this file exists to prevent.
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\nmetadata:\n  author: org\n  count: 3\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertNotIn("E027", [r.code for r in recs])
        data, _ = tsl._parse_frontmatter(
            "---\nname: skill-name\ndescription: A test.\nmetadata:\n  author: org\n  count: 3\n---\n"
        )
        self.assertEqual(data["metadata"], {"author": "org", "count": "3"})

    def test_metadata_nested_structure_fires_e027(self):
        # The spec says "a map from string keys to string values", so a nested
        # mapping inside metadata is not a string value.
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\nmetadata:\n  author: org\n  extra:\n    nested: value\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertIn("E027", [r.code for r in recs])

    def test_compatibility_must_be_a_string(self):
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\ncompatibility:\n  - one\n  - two\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertIn("E024", [r.code for r in recs])


class TestNestedMappingParsing(unittest.TestCase):
    """The parser must distinguish a nested map from a block list."""

    def test_nested_map_becomes_a_dict(self):
        parsed = tsl._parse_simple_yaml("metadata:\n  author: org\n  version: '1.0'")
        self.assertEqual(parsed["metadata"], {"author": "org", "version": "1.0"})

    def test_block_list_still_becomes_a_list(self):
        parsed = tsl._parse_simple_yaml("triggers:\n  - one\n  - two")
        self.assertEqual(parsed["triggers"], ["one", "two"])

    def test_empty_value_key_stays_a_scalar(self):
        # A key with no value and no indented block must not become a list,
        # so E009 Empty 'description' keeps firing.
        parsed = tsl._parse_simple_yaml("description:")
        self.assertEqual(parsed["description"], "")

    def test_nested_map_does_not_swallow_the_next_key(self):
        parsed = tsl._parse_simple_yaml(
            "metadata:\n  author: org\nname: after-map\ndescription: After the map."
        )
        self.assertEqual(parsed["metadata"], {"author": "org"})
        self.assertEqual(parsed["name"], "after-map")
        self.assertEqual(parsed["description"], "After the map.")

    def test_multiple_nested_maps(self):
        parsed = tsl._parse_simple_yaml(
            "metadata:\n  author: org\nother:\n  key: value"
        )
        self.assertEqual(parsed["metadata"], {"author": "org"})
        self.assertEqual(parsed["other"], {"key": "value"})


class TestSpecStrictMode(unittest.TestCase):
    """--spec-strict reports OpenClaw extensions without failing the build."""

    def test_spec_strict_warns_on_extension_fields(self):
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\nversion: 1.0.0\nwhen_to_use: x\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p, {"spec_strict": True})
        self.assertIn("E029", [r.code for r in recs])

    def test_spec_strict_is_silent_on_pure_spec_skills(self):
        p = make_skill(SPEC_EXAMPLE, "pdf-processing")
        recs = tsl.lint_file(p, {"spec_strict": True})
        self.assertNotIn("E029", [r.code for r in recs])

    def test_extension_fields_are_not_errors_without_spec_strict(self):
        p = make_skill(
            "---\nname: skill-name\ndescription: A test.\nversion: 1.0.0\nwhen_to_use: x\n---\n",
            "skill-name",
        )
        recs = tsl.lint_file(p)
        self.assertNotIn("E008", [r.code for r in recs])
        self.assertNotIn("E029", [r.code for r in recs])


class TestSpecFieldSet(unittest.TestCase):
    """The spec allows exactly six fields."""

    def test_spec_fields_set_is_exactly_the_six(self):
        self.assertEqual(
            tsl.SPEC_FIELDS,
            {"name", "description", "license", "compatibility", "metadata", "allowed-tools"},
        )

    def test_version_is_an_extension_not_a_spec_field(self):
        self.assertIn("version", tsl.ALLOWED_KEYS)
        self.assertNotIn("version", tsl.SPEC_FIELDS)


if __name__ == "__main__":
    unittest.main()
