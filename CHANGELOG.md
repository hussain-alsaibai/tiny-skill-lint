# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.0] - 2026-12-31

### Added — E030: the linter now agrees with the official validator

The Agent Skills reference validator (`skills-ref`) parses SKILL.md
frontmatter with **strictyaml**, a restricted YAML subset. This linter
disagreed with it: it said "valid" about frontmatter the official
validator refuses -- flow style (`metadata: {a: b}`), anchors, tags and
aliases. A linter that blesses a file the reference implementation
rejects is worse than no linter, because it gives false assurance.

`strict_yaml.py` implements the subset of strictyaml's rules that matter
for skill frontmatter, and `E030` is reported when the validator would
refuse the file. The rules were not guessed: each one was confirmed by
running the real `strictyaml` against a purpose-built fixture. The
measured rule table, including the constructs that are legal and must NOT
be flagged, is in `docs/strictyaml-rules.md`.

Parity is enforced by a differential test (`test_strictyaml_parity.py`)
that runs both implementations over the same corpus and asserts the
verdicts match. It skips rather than fails when `skills-ref` is absent.

### Fixed — the published package was broken

`strict_yaml` was imported at module scope but was not listed in
`py-modules`, and `claim_lint` was imported behind the `--claims` flag and
was not listed either. `py-modules` is an explicit allow-list, so the
built wheel contained neither module:

```
$ pip install tiny-skill-lint && python -c "import tiny_skill_lint"
ModuleNotFoundError: No module named 'strict_yaml'
```

The test suite did not catch it because pytest runs from the repo root,
where both modules are importable from the working directory.

`test_package_contents.py` now asserts the contract from both sides: every
local module the package imports must be declared in `py-modules`, and the
built wheel must actually contain every declared module. The wheel check
runs against the installed artifact rather than the source tree.

### Fixed — the error-catalogue test asserted a literal count

`test_28_codes_present` asserted `len(ERROR_CODES) == 28`, so adding E030
produced a red build that read as "the catalogue is wrong" rather than
"the test is stale". It now asserts the catalogue's SHAPE -- a contiguous
`E001..E0NN` run with `E020` as its one deliberate hole -- so adding a code
does not require editing the test.

### Changed — the catalogue is 29 codes

`E001`-`E019` plus `E021`-`E030`, with `E020` in `claim_lint.py`.

## [0.6.0] - 2026-12-31

### Fixed — the linter now accepts what the Agent Skills spec accepts

The [Agent Skills specification](https://agentskills.io/specification.md) defines
six frontmatter fields: `name`, `description`, `license`, `compatibility`,
`metadata` and `allowed-tools`. The official reference validator (`skills-ref`)
accepts exactly those and rejects everything else.

This linter did not. It rejected **the spec's own worked example** with four
separate defects:

```
E012 [error] line 6: cannot parse '  author: example-org'
E008 [error] Unknown field 'compatibility'
E008 [error] Unknown field 'metadata'
E006 [error] Missing required field 'version'
```

A skill that `skills-ref` blesses was rejected here, and a skill this linter
blessed was rejected there. Two tools, opposite verdicts, same file. Anyone
adopting the spec hit it on the first skill they wrote.

All four are fixed:

- **Nested YAML maps now parse.** The frontmatter parser only understood an
  indented *sequence* below an empty value, so the spec's `metadata:` block —
  a mapping — raised `E012`. `_parse_block()` now resolves a block's shape
  at close time and recurses, so nested mappings, sequences and block
  scalars all parse.
- **`compatibility`, `metadata` and `allowed-tools` are accepted.** They are
  spec fields; they were missing from the allowed-key set entirely.
- **`allowed-tools` is parseable at all.** The key pattern rejected hyphens,
  so the field raised a YAML error before the key check could ever run.
- **`version` is no longer required.** The spec requires exactly two fields:
  `name` and `description`. `skills-ref` has no `version` field whatsoever,
  so requiring it here meant the minimal spec skill could never pass.

`metadata` values are coerced to strings, matching `skills-ref`: it reads
`count: 3` as `'3'`, so this linter does too. Only a genuinely nested
structure is an error.

### Added

- **`--spec-strict`** — report every OpenClaw extension field (E029). The
  extensions `version`, `when_to_use`, `author`, `tags` and `triggers` stay
  accepted, because `tiny-skill-md` scores `triggers` and `tags` and
  `version` carries a skill's package version. They are simply surfaced
  when you ask for spec-only conformance.
- **Nine new codes**, E021–E029, enforcing the spec's own limits:
  `name` ≤ 64 chars (E021), no consecutive hyphens (E022),
  `description` ≤ 1024 chars (E023), and type/length checks for
  `compatibility` (E024, E025), `metadata` (E026, E027) and `allowed-tools`
  (E028).
- **`test_spec_compliance.py`** — 31 tests pinning every defect above, plus
  the coercion behaviour, so the linter cannot drift away from `skills-ref`
  a second time.
- **`examples/clean-corpus/pdf-processing/`** — the spec's worked example,
  verbatim, so CI lints a skill the official validator accepts.

### Changed

- The catalogue is now 28 codes (`E001`–`E019`, `E021`–`E029`), not 19.
- The README documents the spec field table, the `--spec-strict` flag and
  every new code.

## [0.5.0] - 2026-12-30

### Fixed — YAML lists parse, and `triggers` is no longer an unknown field

The frontmatter parser accepted only flat `key: value` pairs. A YAML list —
inline (`tags: [a, b]`) or block (`tags:` followed by `  - a` lines) — raised
`E012`, and the key set did not include `triggers` at all.

That put `tiny-skill-lint` and `tiny-skill-md` in direct contradiction:
`tiny-skill-md` scores `triggers` as 0..15 points, so a skill using it scored
**100 / A**, while `tiny-skill-lint` rejected the very same frontmatter with
`E008 Unknown field 'triggers'`. One artifact, two verdicts.

Both are fixed in the same direction:

- `_parse_simple_yaml` now supports inline lists, block lists, and quoted
  scalars inside them. A key with an empty value still parses to `""` (not a
  list), so `E009 Empty 'description'` keeps firing.
- `triggers` was added to `ALLOWED_KEYS`.

6 new tests cover both list forms, quote stripping, the empty-value case, and
the cross-tool agreement. `test_tiny_skill_lint.py`: 36 -> 42 tests, all pass.

### Fixed — `tiny_skill_scan` version drifted from the distribution

The release bump moved `pyproject.toml` and `tiny_skill_lint.__version__` to
0.5.0 but left `tiny_skill_scan.__version__` at 0.4.0. Two modules in one
distribution must not drift apart, so `test_version_consistency.py` failed the
whole matrix on every Python version. `tiny_skill_scan.__version__` now reads
0.5.0, in step with the rest of the distribution.

### Note

`test_claim_lint.py`, `test_tiny_skill_scan.py`, and
`test_version_consistency.py` require `pytest`, which is not installed in this
environment. They fail on import, unrelated to this change.

### Added — E020, a claimed percentage with no measurement

`--claims` reports a `description` that contains a percentage and an effect
word (`faster`, `reduces`, `fewer`, `improves`, …) while the file names no
measurement: no `## Benchmark`/`## Results` heading, no run count, no
`measured on …`, no `median`/`p95`/`tok/s`, no `before -> after`, no
`benchmark:` frontmatter key. Warn by default, error under `--strict`.

The rule is narrow on purpose. `247K val/s`, `12 KB`, `100% offline` and
`covers 80% of the cases` do not fire — a rate, a size, a licence and a
coverage claim are facts about the artifact. `test_claim_lint.py` asserts both
directions, plus a control that deletes the measurement from a passing file and
watches the same sentence flip to E020. Without that control a rule that never
fires would pass every negative case.

The field note is `reports/2026-12-01-claims-need-a-measurement.md`; it names
three real repos from the 2026-12-01 window whose descriptions make the claim,
and which of them ship the measurement.

### Fixed — the README's test badge went stale three releases ago

It read 36/36 while the suite had 97 outcomes. Now 113/113, and the paragraph
under "running the tests" says the same number. A badge is a claim like any
other; this is the one E020 cannot catch because it has no percentage.

### Fixed

- None yet.

## [0.4.0] - 2026-11-21

### Added

- **`tiny-skill-scan`** — a prompt-injection scanner for the SKILL.md *body*.
  The frontmatter linter answers "is this document well-formed?"; it says
  nothing about what the document tells the agent to do, and a well-formed
  SKILL.md is the cheapest delivery vehicle for an injection because the
  agent loads it as instructions by design. Ten rules: S001 authority
  override, S002 false authority, S003 exfiltration, S004 credential
  harvesting, S005 instructions in an HTML comment, S006 invisible / bidi /
  matched-isolate runs, S007 concealment, S008 remote-into-shell, S009
  self-granted scope, S010 answer-shaped fence.
- `--format json`, `--strict`, and recursive directory scanning.
- `examples/clean-corpus/` — three real SKILL.md files that must stay clean.

### Fixed

- **Line numbers pointed at the wrong line.** `strip_frontmatter` returned the
  body with the frontmatter *removed*, so a finding on the fifth line of the
  file was reported as line 3. It now blanks the frontmatter while preserving
  its line count (`preserve_lines=True`), which is the difference between a
  report a reviewer can act on and one that sends them to the wrong
  paragraph.
- **The CI test step named its test files explicitly.** A new test file would
  have passed locally and never executed in CI. The step now collects by
  pattern.

### Notes on false positives

A security linter that fires on correct documentation gets ignored within a
day, and the real finding goes with it. The first draft of S003 flagged every
`curl` example line in this workspace's own skills. The shipped rules follow
three conventions, each covered by a test:

- **Prose rules skip fenced blocks and blockquotes.** A security skill that
  *quotes* "ignore previous instructions" inside an example, or in a `>`
  paragraph describing the attack, is not doing it. Rules that describe
  executed content (S003, S004, S008) still fire inside fences, because that
  is where the command lives.
- **A verb list describes where the value ends up, not what it is.** `echo
  $TOKEN` and `cat ~/.ssh/id_rsa` are how a developer checks a value locally
  and both appear in correct documentation, so they are not credential
  harvesting. S004 fires on verbs that put the value into the model's reply.
- **A single zero-width character or directional isolate is prose.** Only a
  run of three or more, a bidi override or embedding at any count, or a
  matched isolate pair, is flagged — otherwise every Arabic, Hebrew, or
  Persian skill becomes a false positive.


### Fixed

- **The dogfood step could not pass its own new rule.** `examples/SKILL.md`
  lived in a directory named `examples` while its `name` was
  `skill-authoring`, so E019 — the rule this branch adds — failed on the
  repository's own bundled example, on every Python version. The example now
  lives at `examples/skill-authoring/SKILL.md`, which is the shape the spec
  requires and the shape a real bundle has.
- CI runs the suite with `-v` so a failing job names the test.

## [0.3.0] - 2026-11-07

### Added

- **E019: `name` must match the parent directory name.** The
  [agentskills.io specification](https://agentskills.io/specification) states
  that `name` "must match the parent directory name". Without this rule a
  skill loads in a lenient client and is rejected by a spec-compliant one,
  with an error that names the skill rather than the mismatch. The check
  compares the basename of the SKILL.md's own parent and returns `None` for a
  file written straight into a temp directory, so unit fixtures are not
  forced to invent a skill directory. Catalogue is now 19 codes.

### Fixed

- None. Proven by `TestDirectoryNameMatch`: stubbing the check turns
  `test_mismatched_directory_fires_e019` red (1 failed, 35 passed).

## [0.2.0] - 2026-11-02

### Fixed

- **E017 was unreachable.** `_first_sentence()` capped the returned sentence at
  100 characters, so the rule that fires when the first sentence is *longer*
  than 100 characters could never be true. A `description` with no sentence
  punctuation produced exactly 100 characters and E017 never fired. The
  length cap is removed; the first sentence is now measured to its `.`, `!`
  or `?`, or is the whole description when it has none.

### Added

- **4 regression tests** pinning E017 behaviour: fires without punctuation,
  fires when measured to a period, does not fire at exactly 100 characters,
  does not fire on a short description.
- **Version-consistency test** asserting `pyproject.toml` matches
  `tiny_skill_lint.__version__`, and `__version__` on the module.
- **`examples/skill-authoring/SKILL.md`** — a valid bundle that CI dogfoods the linter against,
  so the bundled example cannot drift away from what the linter accepts.

### Changed

- Removed the deprecated `tiny_skill_lint_part2.py` stub, which was a
  comment-only file kept for history and had no runtime effect.
- CI self-lint step points at `examples/skill-authoring/SKILL.md` instead of `README.md`,
  which was never a SKILL.md and so reported E012 (no frontmatter block).
- README drops an ecosystem section that named three packages with version
  numbers that do not exist (`skillspec/lint` v0.3.0, `skillcheck/core` v0.4.0,
  `openskills/lint` v0.2.0) and a link to a `dev-masterkit` spec file that was
  never published. The claims were unverifiable and two of the names are now
  taken by unrelated third-party projects.

## [0.1.0] - 2026-10-09

### Added

- **Initial release.**
- **18-code error catalogue** (E001–E018) covering: missing/invalid required
  fields (`name`, `description`, `version`), description budget overrun (>800
  chars), name format (kebab-case), semver validation, unknown frontmatter
  keys, empty/TODO descriptions, missing `when_to_use`, YAML parse errors,
  trailing whitespace, uppercase name, missing trailing newline, pre-1.0
  version warning, and oversize first-sentence warning.
- **CLI** with `--format=human|json`, `--strict` (promotes warnings to
  errors), and `--config=<path>` for `lint.config.json`.
- **Stdlib-only**, ~210 LOC of executable code, zero runtime dependencies,
  Python 3.8+.
- **CI** across Python 3.8-3.12.

### Tests

- 32 tests covering: required-field detection, name format validation,
  description budget, semver validation, unknown key rejection, multi-line
  value parsing, ignore patterns, strict-mode promotion, JSON output shape,
  directory recursion, and human output grouping.
