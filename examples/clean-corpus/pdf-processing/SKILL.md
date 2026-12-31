---
name: pdf-processing
description: Extracts text and tables from PDF files, fills PDF forms, and merges multiple PDFs. Use when working with PDF documents or when the user mentions PDFs, forms, or document extraction.
license: Apache-2.0
compatibility: Requires Python 3.14+ and uv
metadata:
  author: example-org
  version: "1.0"
allowed-tools: Bash(git:*) Bash(jq:*) Read
---

# PDF Processing

## Steps

1. Read the PDF with a text extractor.
2. Verify the extracted text against the source page count.
3. Report the extracted fields.

## Notes

This fixture is the worked example from the Agent Skills specification
(https://agentskills.io/specification.md), reproduced verbatim in the
frontmatter. It exists so the linter is checked against a skill that the
official `skills-ref` validator accepts -- nested `metadata` mapping,
`compatibility`, `allowed-tools`, and no top-level `version`.

The body is a generic PDF walkthrough. It intentionally contains no
prompt-injection patterns, so `tiny-skill-scan` stays quiet on it.
