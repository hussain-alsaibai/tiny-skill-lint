# strictyaml rules, measured against the official validator

The Agent Skills reference validator (`skills-ref validate`) parses frontmatter
with **strictyaml**, not with a normal YAML parser. strictyaml is a restricted
YAML subset. This file records the rules that actually bite, each one
confirmed by running the official validator against a purpose-built fixture.

Reference: `strictyaml/parser.py` -> `StrictYAMLScanner.check_token`.

## The rules

| # | Rule | strictyaml error | Confirmed by |
|---|---|---|---|
| 1 | **No flow style.** `{...}` and `[...]` are rejected outright. | `FlowMappingDisallowed` / "ugly disallowed JSONesque flow mapping" | `tags: [a, b]`, `metadata: {"a": "b"}`, `metadata: {}`, `tags: []` |
| 2 | **No anchors.** `&name` | `AnchorTokenDisallowed` | `description: &a hello` |
| 3 | **No tags.** `!!str` | `TagTokenDisallowed` | `description: !!str hello` |
| 4 | **No aliases.** `*name` | "found undefined alias" | `description: *a` |
| 5 | **A plain scalar may not contain `: ` or end with `:`.** | "mapping values are not allowed here" | `description: a: b`, `description: a : b`, `description: a:`, `name:t` |
| 6 | **A plain scalar may not start with `- `.** | "sequence entries are not allowed here" | `description: - x`, `description: -` |
| 7 | **A plain scalar may not start with a flow indicator.** | "While scanning" | `description: {a}`, `description: [a]` |
| 8 | **A plain scalar may not start with `@` or a backtick.** | "cannot start any token" | `description: @home`, `description: `code`` |
| 9 | **Quotes must be balanced and properly escaped.** | "while scanning a quoted scalar" | `description: "abc` (unterminated) |
| 10 | **Tabs cannot be used for indentation.** | "cannot start any token" | `metadata:\n\ta: b` |
| 11 | **A tab cannot follow a `:` separator.** | "cannot start any token" | `description:\tval` |
| 12 | **Duplicate keys are an error.** | "While parsing" | two `description:` lines |
| 13 | **Frontmatter must parse to a mapping.** | "must be a YAML mapping" | frontmatter that is a bare list or scalar |

## What is still legal

These all pass, and a linter that rejects them is wrong:

- `description: a:b` -- a colon with **no** space after it is a plain scalar
- `description: a - b`, `description: a -b` -- a hyphen not at the start is fine
- `description: a, b` -- commas are fine in a plain scalar
- `description: a # b` -- ` #` starts a comment
- `description: a#b` -- a `#` not preceded by a space is literal
- `description: 50%`, `description: hello!`, `description: what?` -- punctuation is fine
- `description: a & b`, `description: a | b`, `description: a > b` -- fine
- `description: "it's"` and `description: 'a"b'` -- the other quote char is literal inside
- `metadata:` followed by `  a: 3` -- scalars coerce to strings, they are not type errors
- `metadata:` followed by `  a: null` / `  a: ~` -- fine
- `metadata:` nested two deep -- fine
- a blank line inside a mapping -- fine
- CRLF line endings -- fine
- a quoted key `"name": t` -- fine
- `description: "héllo 🦞"` -- fine, non-ASCII is fine

## The practical shape

Block style only. A value that is not a plain scalar must be written as a block:

```yaml
---
name: my-skill
description: A short description.
license: MIT
metadata:
  author: someone
---
```

Never:

```yaml
---
name: my-skill
description: A short description.
tags: [one, two]
metadata: {"author": "someone"}
---
```

The rule of thumb: **if it needs brackets, braces, an ampersand, an asterisk, a
bang, or a backtick, it is not valid frontmatter.** Write it as a block.

## Why this matters for us

`strictyaml` is stricter than the YAML the spec's own prose implies, and much
stricter than what most YAML tooling accepts. A skill that a human reads as
perfectly fine YAML can be rejected outright by the official validator. Our
own `tiny-skill-lint` originally accepted flow-style frontmatter, which meant
it passed skills the official validator rejects -- the worst kind of bug for a
linter, because it says "valid" about something that is not.
