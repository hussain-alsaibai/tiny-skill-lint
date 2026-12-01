# Claimed percentages need a named measurement

Field note, 2026-12-01. Companion to `trend-report-2026-12-01.md` §2.

Three of the top skill repositories created in the last three weeks advertise a
number in their own `description`:

| Repo | Claim in description | Measurement in repo |
| --- | --- | --- |
| `Dodaios/ste80-humanizer` | "rewrites text 80% of the time… removes AI tells" | not in the description |
| `mankidev/antialgorithm` | paired-sample showcase image | **yes** — six runs per arm, with the selection method stated |
| `sybil-solutions/inference-optimisation-skill` | speedups per run | **yes** — hardware, quant, engine and a linked hill-climb log per row |

The middle one is the model to copy, and it costs almost nothing: it shows the
**same prompt six times without the skill and six times with it**, says which
batch is which, and admits the "with" row was "picked from about a dozen runs
made while the skill was still being written". That last clause is what makes
the image evidence instead of marketing.

The last one goes further: step 1 of its procedure is *compute the theoretical
ceiling*. A number 4% under theory and a number 40% under theory are different
findings, and only the ceiling tells you which one you have.

## The rule in the linter

`tiny-skill-lint --claims` now emits **E020 (warn)** when a `description`
contains a percentage **and** an effect word (`faster`, `reduces`, `fewer`,
`improves`, …) and the file names no measurement anywhere.

Any one of these silences it:

- a `## Benchmark`, `## Measurements`, `## Results` or `## Evaluation` heading
- `N runs` / `N samples` / `N trials`
- `measured on <hardware>`
- `median`, `p50`, `p95`, `p99`, `throughput`, `tok/s`, `ops/s`
- `before → after`, `paired`, `control group`, `interleaved`
- a `benchmark:` key in the frontmatter

## What it deliberately does not flag

A linter that demands evidence for a file size gets switched off before it
catches the one number that mattered. So the rule fires only on an *effect*
claim next to a percentage:

| description | E020? | why |
| --- | --- | --- |
| `247K val/s` | no | a rate, no comparative |
| `Python 3.8+, 12 KB, MIT` | no | facts about the artifact |
| `Works 100% offline` | no | completeness |
| `Validates 80% of the cases Pydantic does` | no | coverage, no effect word |
| `Cuts token spend 41%` | **yes** | effect + percentage, no source |
| `Turns a repo into docs 60% faster` | **yes** | same |

Both directions are in `test_claim_lint.py`, including a control that removes
the measurement from a passing document and watches the same sentence flip to
`E020` — without that control, a rule that never fires would pass every
"must not fire" case.

## Why a warning, not an error

An unmeasured percentage is a documentation debt, not a malformed file. `--strict`
promotes it to an error for repos that want the gate (ours do, for anything we
publish), and the default leaves it visible in the `human` and `json` output
without breaking someone else's CI on day one.

## Try it

```bash
tiny-skill-lint skills/ --claims
tiny-skill-lint skills/ --claims --strict --format=json
```
