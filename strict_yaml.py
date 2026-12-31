"""Strict-YAML parity with the official Agent Skills validator.

The reference validator (``skills-ref validate``) parses SKILL.md frontmatter
with **strictyaml**, a restricted YAML subset. This module reimplements the
subset of strictyaml's rules that actually matter for skill frontmatter, so
that this linter agrees with the reference implementation on the same file.

Why bother: a linter that says "valid" about a file the official validator
rejects is worse than no linter, because it gives false assurance. Before
this module existed, this linter accepted flow-style frontmatter, anchors,
tags and aliases -- all of which strictyaml rejects outright.

Every rule below was confirmed by running the real ``strictyaml`` against a
purpose-built fixture. The measured rule table lives in
``docs/strictyaml-rules.md``.

The rules, in short:

* No flow style. ``[a, b]`` and ``{a: b}`` are rejected outright.
* No anchors (``&a``), no tags (``!!str``), no aliases (``*a``).
* A plain scalar may not contain ``": "`` and may not end with ``":"``.
* A plain scalar may not *start* with ``- ``, ``? ``, ``,``, ``]``, ``}``,
  ``%``, ``@``, ``` ` ``` or ``!``.
* A key must be followed by ``": "`` -- ``name:t`` is a plain scalar, not a
  mapping. A colon inside a key is fine as long as it is not followed by a
  space (``http://x: t`` is a valid mapping).
* Tabs may not be used for indentation, may not follow the ``:`` separator,
  and may not appear in a plain scalar. They *are* fine inside a quoted
  scalar or a block scalar's content.
* Duplicate keys are an error, at any nesting level.
* Quotes must be balanced; a double-quoted scalar may only use legal escapes.

And just as importantly, the constructs that must **not** be flagged:

* ``a:b`` -- a colon with no space after it is a plain scalar.
* ``a - b``, ``a -b`` -- a hyphen not at the start is fine.
* ``a, b`` -- commas are fine mid-scalar; only a *leading* comma is not.
* ``a # b`` -- ``" #"`` starts a comment.
* ``50%``, ``hello!``, ``what?`` -- punctuation mid-scalar is fine.
* ``a & b``, ``a | b``, ``a > b`` -- fine mid-scalar.
* ``"it's"`` and ``'a"b'`` -- the other quote char is literal inside.
* Scalars coerce to strings -- ``count: 3`` is legal, not a type error.
* A quoted key -- ``"name": t`` -- is legal.
* A key may have spaces before the colon -- ``name : t`` -- is legal.
* Block scalars (``|``, ``>``) and their chomping indicators are legal.
* ``?x`` and ``:x`` are legal; ``? x`` and ``: `` are not.
"""

from __future__ import annotations

import re

# Characters that may not start a plain scalar. Note that ``-`` and ``?``
# are only forbidden when followed by a space, and ``#`` is only a comment
# when it is the first character or preceded by a space.
STRICT_YAML_FORBIDDEN_START = ("[", "]", "{", "}", ",", "%", "@", "`", "!")

# A plain scalar may not contain ": " and may not end with ":".
STRICT_YAML_COLON_RE = re.compile(r":(?:\s|$)")

# Escapes allowed inside a double-quoted scalar.
STRICT_YAML_ESCAPES = set('"\\/bfnrt0abvN_LPuxU')

# A block scalar indicator: "|", ">", optionally with a chomping or
# indentation indicator, optionally followed by a comment.
STRICT_YAML_BLOCK_SCALAR_RE = re.compile(r"^[|>][+-]?\d*\s*(#.*)?$")


def split_comment(value):
    """Split a plain scalar from a trailing comment.

    A ``#`` only starts a comment when it is at the start of the value or
    preceded by whitespace. ``a#b`` is a literal scalar; ``a # b`` is the
    scalar ``a`` followed by a comment.
    """
    for index, char in enumerate(value):
        if char == "#" and (index == 0 or value[index - 1].isspace()):
            return value[:index].rstrip(), value[index:].strip()
    return value, ""


def split_key(line):
    """Split a ``key: value`` line into ``(key, value)``.

    Returns ``(None, "")`` when the line is not a mapping entry.

    A colon only separates a key from a value when it is followed by
    whitespace or ends the line. That is what makes ``name:t`` a plain
    scalar rather than a mapping, and what makes ``http://x: t`` a valid
    mapping with the key ``http://x``.
    """
    quote = None
    index = 0
    length = len(line)

    while index < length:
        char = line[index]

        if quote is not None:
            if char == quote:
                # A doubled single quote is an escaped quote, not a close.
                if quote == "'" and index + 1 < length and line[index + 1] == "'":
                    index += 2
                    continue
                quote = None
            elif char == "\\" and quote == '"':
                index += 2
                continue
            index += 1
            continue

        if char in ('"', "'"):
            quote = char
            index += 1
            continue

        if char == ":":
            if index + 1 >= length or line[index + 1].isspace():
                return line[:index].strip(), line[index + 1:].strip()
            # Not a separator: the colon belongs to the key.

        index += 1

    return None, ""


def _check_plain_scalar(value, line_no, where):
    """Check one plain scalar. Returns a list of ``(line_no, message)``."""
    problems = []
    scalar, _comment = split_comment(value)

    if not scalar:
        # The whole value was a comment, so the key has an empty value.
        # strictyaml accepts that ("description: # c" parses fine).
        return problems

    first = scalar[0]

    if first in ("[", "{"):
        problems.append((line_no, "flow style is not allowed (write '" + where + "' as a block)"))
        return problems
    if first in ("]", "}"):
        problems.append((line_no, "a plain scalar may not start with '" + first + "'"))
        return problems
    if first == ",":
        problems.append((line_no, "a plain scalar may not start with ','"))
        return problems
    if first == "%":
        problems.append((line_no, "a plain scalar may not start with '%'"))
        return problems
    if first == "@":
        problems.append((line_no, "a plain scalar may not start with '@'"))
        return problems
    if first == "`":
        problems.append((line_no, "a plain scalar may not start with '`'"))
        return problems
    if first == "!":
        problems.append((line_no, "tags are not allowed"))
        return problems
    if first == "&":
        problems.append((line_no, "anchors are not allowed"))
        return problems
    if first == "*":
        problems.append((line_no, "aliases are not allowed"))
        return problems

    # "- " and "? " open a sequence and an explicit key respectively.
    if scalar.startswith("- ") or scalar == "-":
        problems.append((line_no, "a plain scalar may not start with '-' (quote the value)"))
        return problems
    if scalar.startswith("? ") or scalar == "?":
        problems.append((line_no, "a plain scalar may not start with '?' (quote the value)"))
        return problems

    # ": " or a trailing ":" would make it a nested mapping.
    if STRICT_YAML_COLON_RE.search(scalar):
        problems.append((line_no, "a plain scalar may not contain ': ' (quote the value)"))
        return problems

    return problems


def _check_quoted_scalar(value, line_no):
    """Check a quoted scalar. Returns a list of ``(line_no, message)``."""
    quote = value[0]
    if len(value) < 2 or not value.endswith(quote):
        return [(line_no, "unterminated quoted string")]

    body = value[1:-1]

    if quote == "'":
        # A single-quoted scalar treats '' as an escaped quote; any other
        # quote character is literal.
        return []

    index = 0
    while index < len(body):
        if body[index] == "\\":
            if index + 1 >= len(body):
                return [(line_no, "dangling escape in a quoted string")]
            if body[index + 1] not in STRICT_YAML_ESCAPES:
                return [(line_no, "unknown escape '\\" + body[index + 1]
                        + "' in a double-quoted string")]
            index += 2
            continue
        index += 1
    return []


def _find_quoted_end(value, quote):
    """Find where a quoted scalar ends. Returns the index after the closing
    quote, or ``-1`` when the scalar is not terminated.

    A quoted scalar must be the whole value. Anything other than a comment
    after the closing quote is a parse error, and a quoted scalar that runs
    past the end of the line is unterminated.
    """
    index = 1
    length = len(value)

    while index < length:
        char = value[index]
        if char == "\\" and quote == '"':
            index += 2
            continue
        if char == quote:
            if quote == "'" and index + 1 < length and value[index + 1] == "'":
                index += 2
                continue
            return index + 1
        index += 1

    return -1


def _check_quoted_value(value, line_no):
    """Check a value that starts with a quote.

    The quoted scalar has to be the entire value. ``"a"x`` and ``"a",b`` are
    parse errors; ``"a" # comment`` is fine.
    """
    quote = value[0]
    end = _find_quoted_end(value, quote)

    if end < 0:
        return [(line_no, "unterminated quoted string")]

    rest = value[end:].strip()
    if rest and not rest.startswith("#"):
        return [(line_no, "unexpected text after a quoted value")]

    return _check_quoted_scalar(value[:end], line_no)


def check_value(value, line_no, where):
    """Check one value (the text after ``key:``)."""
    value = value.strip()
    if not value:
        return []

    if value[0] in ('"', "'"):
        return _check_quoted_value(value, line_no)

    if STRICT_YAML_BLOCK_SCALAR_RE.match(value):
        # A block scalar header: its content is checked as part of the block.
        return []

    return _check_plain_scalar(value, line_no, where)


def _check_tab(raw_line, line_no):
    """Check a tab character in one line. Returns a list of findings."""
    leading = raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]
    if "\t" in leading:
        return [(line_no, "tab character used for indentation")]

    rest = raw_line[len(leading):]
    if not rest.strip():
        return []
    if rest[0] in ('"', "'"):
        # A tab inside a quoted scalar is legal.
        return []

    key, value = split_key(rest)
    if key is not None:
        separator = rest.index(":")
        if rest[separator + 1: separator + 2] == "\t":
            return [(line_no, "tab character after the ':' separator")]
        return [(line_no, "tab character in a plain scalar")]

    return [(line_no, "tab character in a plain scalar")]


def _check_block_entry(stripped, line_no, scope):
    """Check one indented line: a nested mapping entry or a sequence item."""
    problems = []

    if stripped.startswith("- "):
        item = stripped[2:].strip()
        if not item:
            return problems
        key, value = split_key(item)
        if key is not None:
            # A mapping inside a sequence entry.
            _record_key(scope, key, line_no, problems)
            problems += check_value(value, line_no, key)
            return problems
        problems += check_value(item, line_no, "item")
        return problems

    key, value = split_key(stripped)
    if key is None:
        # Not a mapping entry. strictyaml would reject it.
        problems.append((line_no, "line is not a 'key: value' mapping entry"))
        return problems

    _record_key(scope, key, line_no, problems)
    problems += check_value(value, line_no, key)
    return problems


def _record_key(scope, key, line_no, problems):
    """Record a key in its scope, flagging a duplicate."""
    if key in scope:
        problems.append((line_no, "duplicate key '" + key + "' (first seen on line "
                         + str(scope[key]) + ")"))
    else:
        scope[key] = line_no


def check_strict_yaml(frontmatter_text):
    """Return a list of strictyaml violations in a frontmatter block.

    Returns a list of ``(line_number, message)`` tuples. An empty list means
    the frontmatter is acceptable to strictyaml.
    """
    problems = []
    lines = frontmatter_text.splitlines()

    # A stack of (indent, scope) for nested mappings, so duplicate keys are
    # detected at every level rather than only at the top. The root scope
    # covers the top-level mapping.
    root_scope = {}
    scopes = [(0, root_scope)]

    # Set while inside a block scalar, whose content is free-form.
    block_scalar_indent = None

    for index, raw_line in enumerate(lines):
        line_no = index + 1

        if "\t" in raw_line and block_scalar_indent is None:
            problems += _check_tab(raw_line, line_no)

        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(raw_line) - len(raw_line.lstrip(" "))

        # Inside a block scalar, content is free-form.
        if block_scalar_indent is not None:
            if indent > block_scalar_indent or not raw_line.strip():
                continue
            block_scalar_indent = None

        # An indented line belongs to a block: a nested mapping or a
        # sequence. Its values follow the same rules.
        if indent > 0:
            # Pop every scope that is at or below this indent, then reuse
            # the enclosing scope. Two keys at the same indent are in the
            # same block, so a repeated one is a duplicate.
            while len(scopes) > 1 and scopes[-1][0] >= indent:
                scopes.pop()
            scope = scopes[-1][1]
            problems += _check_block_entry(stripped, line_no, scope)
            continue

        # A top-level line must be a mapping entry.
        key, value = split_key(stripped)
        if key is None:
            problems.append((line_no, "line is not a 'key: value' mapping entry"))
            continue

        scopes = [(0, root_scope)]
        _record_key(root_scope, key, line_no, problems)
        problems += check_value(value, line_no, key)

        # A key with an empty value opens a block; a block scalar opens a
        # region whose content is free-form.
        if not value.strip():
            scopes.append((indent, {}))
        elif STRICT_YAML_BLOCK_SCALAR_RE.match(value.strip()):
            block_scalar_indent = indent

    return problems
