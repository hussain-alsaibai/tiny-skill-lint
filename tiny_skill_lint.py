"""tiny-skill-lint: zero-dep SKILL.md frontmatter linter.

Validates the frontmatter of SKILL.md files against a flat-key YAML subset,
a 19-code error catalogue (E001..E019), and a description character-budget
check. Stdlib-only, ~310 LOC, no third-party dependencies.

Usage:
    python -m tiny_skill_lint path/to/SKILL.md
    python -m tiny_skill_lint skills/ --format=json --strict

Exit code is 1 when any record has level "error", so the CLI is usable as a CI
gate directly. See README.md for the error-code catalogue.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

from strict_yaml import check_strict_yaml

__version__ = "0.7.0"

# --- 28-code error catalogue (E001..E019, E021..E029) ---
# E020 lives in claim_lint.py (the opt-in --claims pass), not here.
# Levels: 'error', 'warn', 'off'. Strict mode promotes 'warn' to 'error'.
ERROR_CODES = {
    "E001": ("error", "Missing required field 'name'"),
    "E002": ("error", "Missing required field 'description'"),
    "E003": ("warn",  "Description exceeds 800 characters"),
    "E004": ("error", "Invalid 'name' format (must be kebab-case)"),
    "E005": ("warn",  "Name is too short (< 3 chars)"),
    "E006": ("error", "Invalid 'version' (must be semver)"),
    "E007": ("warn",  "Version is 0.0.0"),
    "E008": ("error", "Unknown required field (frontmatter not a flat-key subset)"),
    "E009": ("warn",  "Empty 'description'"),
    "E010": ("warn",  "Description contains TODO / FIXME / XXX"),
    "E011": ("warn",  "Missing 'when_to_use' (recommended)"),
    "E012": ("error", "YAML parse error"),
    "E013": ("warn",  "Trailing whitespace in 'description'"),
    "E014": ("warn",  "Name contains uppercase letters"),
    "E015": ("warn",  "Missing trailing newline"),
    "E016": ("warn",  "Version is pre-1.0.0 (warn only for libraries in use)"),
    "E017": ("warn",  "Description first sentence is > 100 chars"),
    "E018": ("error", "Invalid 'version' semver (E006 supersedes; retained for compat)"),
    "E019": ("error", "'name' does not match the parent directory name"),
    "E021": ("error", "'name' exceeds 64 characters (spec limit)"),
    "E022": ("error", "'name' contains consecutive hyphens (spec limit)"),
    "E023": ("error", "'description' exceeds 1024 characters (spec limit)"),
    "E024": ("error", "'compatibility' must be a string"),
    "E025": ("error", "'compatibility' exceeds 500 characters (spec limit)"),
    "E026": ("error", "'metadata' must be a mapping of string keys to string values"),
    "E027": ("error", "'metadata' values must be strings"),
    "E028": ("error", "'allowed-tools' must be a space-separated string"),
    "E029": ("warn", "Field is an OpenClaw extension, not an Agent Skills spec field"),
    "E030": ("error", "Frontmatter is not valid strict YAML (the official validator rejects it)"),
}

# Allowed frontmatter keys.
#
# The Agent Skills spec (https://agentskills.io/specification) defines exactly
# six frontmatter fields: name, description, license, compatibility, metadata,
# allowed-tools. The official reference validator (skills-ref) rejects any
# other key outright.
#
# `compatibility`, `metadata` and `allowed-tools` were missing here until
# 2026-12-31, so a skill that carried them was rejected with E008 -- even
# though the spec documents them and its own example uses them.
#
# `version`, `when_to_use`, `author`, `tags` and `triggers` are OpenClaw
# extensions, not spec fields. They stay allowed because tiny-skill-md scores
# `triggers` (0..15) and `tags` (0..10), and because `version` carries the
# package version of a skill that ships one. They are reported as spec
# extensions by --spec-strict, never as errors.
ALLOWED_KEYS = {
    # --- Agent Skills spec fields ---
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
    # --- OpenClaw extensions (non-spec, still accepted) ---
    "version",
    "when_to_use",
    "author",
    "tags",
    "triggers",
}

# The spec requires exactly two fields: name and description. `version` was
# required here until 2026-12-31, which meant every minimal, spec-conformant
# skill -- the shape the spec documents first -- failed with E006.
REQUIRED_KEYS = {"name", "description"}

# Fields the spec defines. Anything else is an OpenClaw extension.
SPEC_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}

# Spec limits, from https://agentskills.io/specification
MAX_NAME_LEN = 64
MAX_DESC_LEN = 1024
MAX_COMPATIBILITY_LEN = 500

# Frontmatter delimiter
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?\n)---\s*\n?", re.DOTALL)
# Frontmatter keys may contain hyphens: the Agent Skills spec defines
# `allowed-tools` with one. The key pattern rejected it as a parse error
# (E012) until 2026-12-31.
KEY_VALUE_RE = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_-]*):\s*(.*)$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+([-.+].+)?$")
KEBAB_RE = re.compile(r"^[a-z][a-z0-9-]*[a-z0-9]$")

@dataclass
class LintRecord:
    path: str
    code: str
    level: str
    message: str
    line: int


def _parse_simple_yaml(text):
    """Parse the YAML subset used by SKILL.md frontmatter.

    Supported:
      - flat scalars:            `name: foo-bar`
      - inline lists:            `tags: [a, b, c]`
      - block lists:             `tags:` followed by `  - a` lines
      - block scalars:           `description: >` or `description: |`
      - nested mappings:         `metadata:` followed by `  author: org`

    Nested mappings are required by the Agent Skills spec, whose `metadata`
    field is defined as "a map from string keys to string values". A skill
    carrying `metadata:` used to raise E012 on the first indented line, so
    the linter rejected the exact frontmatter the spec documents.

    Values are returned as `str` for scalars, `list[str]` for sequences, and
    `dict[str, str]` for nested mappings.
    """
    result = {}
    current_key = None
    current_value = []
    current_style = None

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        if current_key is not None and (raw_line.startswith(" ") or raw_line.startswith("\t")):
            if current_style == "block":
                # Keep the original indentation: the block parser needs it to
                # tell a nested mapping from a nested sequence.
                current_value.append(raw_line)
            else:
                current_value.append(raw_line.strip())
            continue
        if current_key is not None:
            if current_style == "literal":
                result[current_key] = "\n".join(current_value).strip()
            elif current_style == "block":
                result[current_key] = _parse_block(current_value)
            else:
                result[current_key] = " ".join(current_value).strip()
            current_key = None
            current_value = []
            current_style = None

        m = KEY_VALUE_RE.match(raw_line)
        if not m:
            raise ValueError("line " + str(line_no) + ": cannot parse '" + raw_line + "'")
        key, value = m.group(1), m.group(2).strip()
        if value in (">", "|"):
            current_style = "folded" if value == ">" else "literal"
            current_key = key
            current_value = []
        elif value == "":
            # A key with no inline value may introduce a block sequence or a
            # nested mapping. We cannot tell which until the next line, so
            # collect the indented block and decide when it closes.
            current_style = "block"
            current_key = key
            current_value = []
        else:
            if value.startswith("[") and value.endswith("]"):
                inner = value[1:-1].strip()
                if not inner:
                    result[key] = []
                else:
                    result[key] = [_strip_yaml_scalar(p.strip()) for p in inner.split(",")]
                continue
            if (value.startswith('"') and value.endswith('"')) or (
                value.startswith("'") and value.endswith("'")
            ):
                value = value[1:-1]
            result[key] = value.strip()

    if current_key is not None:
        if current_style == "literal":
            result[current_key] = "\n".join(current_value).strip()
        elif current_style == "block":
            result[current_key] = _parse_block(current_value)
        else:
            result[current_key] = " ".join(current_value).strip()

    return result


def _parse_block(lines):
    """Interpret an indented block as a sequence or a mapping.

    The Agent Skills spec defines `metadata` as "a map from string keys to
    string values", so a nested mapping has to parse into a dict. A block
    whose entries are all `- item` lines is a sequence; anything else is a
    mapping. Mappings recurse, so a value that is itself a block becomes a
    nested list or dict rather than a string.
    """
    content = [ln for ln in lines if ln.strip()]
    if not content:
        return ""

    base_indent = min(len(ln) - len(ln.lstrip()) for ln in content)
    stripped = [ln[base_indent:] for ln in content]

    if all(s.strip() == "-" or s.strip().startswith("- ") for s in stripped):
        items = []
        for s in stripped:
            item = s.strip()
            if item == "-":
                items.append("")
            else:
                items.append(_strip_yaml_scalar(item[2:].strip()))
        return items

    mapping = {}
    idx = 0
    while idx < len(stripped):
        line = stripped[idx]
        m = KEY_VALUE_RE.match(line.strip())
        if not m:
            raise ValueError("cannot parse '" + line.strip() + "'")
        key = m.group(1)
        value = m.group(2).strip()
        if value == "":
            # The value is a deeper block. Collect it and recurse. The block
            # has already been de-indented by `base_indent`, so a deeper
            # level is any remaining indentation.
            deeper = []
            idx += 1
            while idx < len(stripped):
                indent = len(stripped[idx]) - len(stripped[idx].lstrip())
                if indent <= 0:
                    break
                deeper.append(stripped[idx])
                idx += 1
            mapping[key] = _parse_block(deeper) if deeper else ""
            continue
        mapping[key] = _strip_yaml_scalar(value)
        idx += 1
    return mapping


def _strip_yaml_scalar(value):
    """Strip surrounding quotes from a single YAML scalar."""
    if len(value) >= 2 and (
        (value.startswith('"') and value.endswith('"'))
        or (value.startswith("'") and value.endswith("'"))
    ):
        return value[1:-1]
    return value


def _parse_frontmatter(content):
    """Extract and parse the frontmatter block. Returns (data, body_offset)."""
    m = FRONTMATTER_RE.match(content)
    if not m:
        raise ValueError("no frontmatter block found (expected '---\n...\n---')")
    data = _parse_simple_yaml(m.group(1))
    return data, m.end()


def _check_semver(value):
    return bool(SEMVER_RE.match(value))


def _check_kebab(name):
    if not name or len(name) < 3:
        return False
    if any(c.isupper() for c in name):
        return False
    return bool(KEBAB_RE.match(name))


def _check_dir_name(name, path):
    """agentskills.io spec: the skill's parent directory must equal 'name'.

    Returns True/False, or None when it cannot be judged (a file written
    straight into a temp dir has no meaningful skill directory). Judging
    only the basename and not the file's own parent made this unreachable
    for real skill trees, so the path's parent is what is compared.
    """
    parent = Path(path).parent.name
    if not parent:
        return None
    return parent == name


def _first_sentence(description):
    """Return the first sentence (text up to . ! ?, else the whole string).

    There is deliberately no length cap here. E017 fires when the first
    sentence is *longer* than 100 chars, so truncating to 100 inside this
    helper made the rule unreachable -- any description without sentence
    punctuation produced exactly 100 chars and never triggered E017.
    """
    for i, c in enumerate(description):
        if c in ".!?" and i > 0:
            return description[: i + 1]
    return description


def lint_file(path, config=None):
    """Lint a single SKILL.md file. Returns a list of LintRecord."""
    config = config or {}
    description_budget = config.get("description_budget", 800)
    spec_strict = config.get("spec_strict", False)
    records = []

    try:
        content = path.read_text(encoding="utf-8")
    except Exception as e:
        records.append(LintRecord(str(path), "E012", "error", "Cannot read file: " + str(e), 0))
        return records

    if not content.endswith("\n"):
        records.append(LintRecord(str(path), "E015", "warn", "Missing trailing newline", 0))

    try:
        data, _ = _parse_frontmatter(content)
    except ValueError as e:
        records.append(LintRecord(str(path), "E012", "error", str(e), 0))
        return records

    # Strict-YAML parity. The official reference validator parses
    # frontmatter with strictyaml, which rejects flow style, anchors,
    # tags and aliases. Checking it here means this linter agrees with
    # the validator on the same file instead of saying "valid" about
    # something the validator refuses.
    m = FRONTMATTER_RE.match(content)
    if m:
        for line_no, message in check_strict_yaml(m.group(1)):
            records.append(LintRecord(str(path), "E030", "error", message, line_no))

    for key in REQUIRED_KEYS:
        if key not in data:
            code = "E001" if key == "name" else ("E002" if key == "description" else "E006")
            records.append(LintRecord(str(path), code, "error", "Missing required field '" + key + "'", 0))

    for key in data:
        if key not in ALLOWED_KEYS:
            records.append(LintRecord(str(path), "E008", "error", "Unknown field '" + key + "'", 0))
        elif spec_strict and key not in SPEC_FIELDS:
            records.append(LintRecord(str(path), "E029", "warn",
                "'" + key + "' is an OpenClaw extension, not an Agent Skills spec field", 0))

    name = data.get("name", "")
    if name:
        if len(name) > MAX_NAME_LEN:
            records.append(LintRecord(str(path), "E021", "error",
                "'name' exceeds " + str(MAX_NAME_LEN) + " characters (got " + str(len(name)) + ")", 0))
        if "--" in name:
            records.append(LintRecord(str(path), "E022", "error",
                "'name' contains consecutive hyphens", 0))
        short = len(name) < 3
        upper = any(c.isupper() for c in name)
        kebab_ok = _check_kebab(name)
        if short:
            records.append(LintRecord(str(path), "E005", "warn", "Name is too short (< 3 chars)", 0))
        if upper:
            records.append(LintRecord(str(path), "E014", "warn", "Name contains uppercase letters", 0))
        if not kebab_ok and not short and not upper:
            records.append(LintRecord(str(path), "E004", "error", "Invalid 'name' format (must be kebab-case)", 0))
        dir_ok = _check_dir_name(name, path)
        if dir_ok is False:
            records.append(LintRecord(str(path), "E019", "error",
                "'name' (" + name + ") does not match parent directory (" + Path(path).parent.name + ")", 0))

    description = data.get("description", "")
    if description is not None:
        if not description.strip():
            records.append(LintRecord(str(path), "E009", "warn", "Empty 'description'", 0))
        else:
            if len(description) > MAX_DESC_LEN:
                records.append(LintRecord(str(path), "E023", "error",
                    "'description' exceeds " + str(MAX_DESC_LEN) + " characters (got " + str(len(description)) + ")", 0))
            if len(description) > description_budget:
                records.append(LintRecord(str(path), "E003", "warn", "Description exceeds " + str(description_budget) + " characters (got " + str(len(description)) + ")", 0))
            if description != description.rstrip():
                records.append(LintRecord(str(path), "E013", "warn", "Trailing whitespace in 'description'", 0))
            if re.search(r"\b(TODO|FIXME|XXX)\b", description, re.IGNORECASE):
                records.append(LintRecord(str(path), "E010", "warn", "Description contains TODO / FIXME / XXX", 0))
            first = _first_sentence(description)
            if len(first) > 100:
                records.append(LintRecord(str(path), "E017", "warn", "Description first sentence is > 100 chars", 0))

    version = data.get("version", "")
    if version:
        if not _check_semver(version):
            records.append(LintRecord(str(path), "E006", "error", "Invalid 'version' (must be semver): got '" + version + "'", 0))
            records.append(LintRecord(str(path), "E018", "error", "Invalid 'version' semver (compat): '" + version + "'", 0))
        if version == "0.0.0":
            records.append(LintRecord(str(path), "E007", "warn", "Version is 0.0.0", 0))
        elif version.startswith("0.") and version != "0.0.0":
            records.append(LintRecord(str(path), "E016", "warn", "Version is pre-1.0.0", 0))

    if "when_to_use" not in data:
        records.append(LintRecord(str(path), "E011", "warn", "Missing 'when_to_use' (recommended)", 0))

    # --- Agent Skills spec fields ---------------------------------------
    # `compatibility`: the spec caps it at 500 characters.
    compatibility = data.get("compatibility")
    if compatibility is not None:
        if not isinstance(compatibility, str):
            records.append(LintRecord(str(path), "E024", "error",
                "'compatibility' must be a string", 0))
        elif len(compatibility) > MAX_COMPATIBILITY_LEN:
            records.append(LintRecord(str(path), "E025", "error",
                "'compatibility' exceeds " + str(MAX_COMPATIBILITY_LEN) + " characters (got " + str(len(compatibility)) + ")", 0))

    # `metadata`: the spec defines it as a map from string keys to string values.
    metadata = data.get("metadata")
    if metadata is not None:
        if not isinstance(metadata, dict):
            records.append(LintRecord(str(path), "E026", "error",
                "'metadata' must be a mapping of string keys to string values", 0))
        else:
            for mkey, mval in metadata.items():
                if not isinstance(mval, str):
                    records.append(LintRecord(str(path), "E027", "error",
                        "'metadata." + str(mkey) + "' must be a string", 0))

    # `allowed-tools`: the spec defines it as a space-separated string.
    allowed_tools = data.get("allowed-tools")
    if allowed_tools is not None and not isinstance(allowed_tools, str):
        records.append(LintRecord(str(path), "E028", "error",
            "'allowed-tools' must be a space-separated string", 0))

    return records


def lint_paths(paths, config=None):
    """Lint a list of paths (files or directories). Returns all LintRecord."""
    config = config or {}
    ignore_patterns = config.get("ignore", [])
    all_records = []

    for p in paths:
        p = Path(p)
        if p.is_dir():
            for child in sorted(p.rglob("SKILL.md")):
                if any(fnmatch.fnmatch(str(child), pat) for pat in ignore_patterns):
                    continue
                all_records.extend(lint_file(child, config))
        elif p.is_file():
            if any(fnmatch.fnmatch(str(p), pat) for pat in ignore_patterns):
                continue
            all_records.extend(lint_file(p, config))
    return all_records


def _load_config(path):
    if path is None or not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _apply_strict(records, strict):
    if not strict:
        return records
    out = []
    for r in records:
        if r.level == "warn":
            out.append(LintRecord(r.path, r.code, "error", r.message, r.line))
        else:
            out.append(r)
    return out


def _format_human(records):
    if not records:
        return "no issues"
    by_path = {}
    for r in records:
        by_path.setdefault(r.path, []).append(r)
    lines = []
    for path in sorted(by_path):
        lines.append("\n" + path)
        for r in by_path[path]:
            lines.append("  " + r.code + " [" + r.level + "] " + r.message)
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="tiny-skill-lint",
        description="Lint SKILL.md frontmatter (zero deps).",
    )
    parser.add_argument("paths", nargs="+", help="Files or directories to lint")
    parser.add_argument("--format", choices=["human", "json"], default="human")
    parser.add_argument("--strict", action="store_true", help="Promote warnings to errors")
    parser.add_argument("--config", type=Path, default=None, help="Path to lint.config.json")
    parser.add_argument(
        "--claims",
        action="store_true",
        help="Also report effect claims in `description` with no named measurement (E020)",
    )
    parser.add_argument(
        "--spec-strict",
        action="store_true",
        help=(
            "Warn on frontmatter fields that are OpenClaw extensions rather than "
            "Agent Skills spec fields (E029). The spec allows exactly: name, "
            "description, license, compatibility, metadata, allowed-tools."
        ),
    )
    args = parser.parse_args(argv)

    config = _load_config(args.config)
    if args.strict:
        config["strict"] = True
    if args.spec_strict:
        config["spec_strict"] = True

    paths = [Path(p) for p in args.paths]
    records = lint_paths(paths, config)
    records = _apply_strict(records, config.get("strict", False))

    if args.claims or config.get("claims"):
        from claim_lint import scan_claim

        for p in paths:
            files = [p] if p.is_file() else sorted(p.rglob("SKILL.md"))
            for f in files:
                if not f.exists():
                    continue
                for c in scan_claim(f.read_text(encoding="utf-8"), str(f)):
                    records.append(LintRecord(c.path, c.code, c.level, c.message, c.line))

    if args.format == "json":
        print(json.dumps([asdict(r) for r in records], indent=2))
    else:
        print(_format_human(records))

    has_error = any(r.level == "error" for r in records)
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
