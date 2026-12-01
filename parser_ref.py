"""Reference SKILL.md frontmatter parser for the skill-compat corpus.

This is the rule set the corpus expectations encode. It is deliberately a
small YAML *subset* parser (stdlib only), not a full YAML implementation.

Public API
----------
parse_skill_file(path) -> dict
parse_skill_text(text) -> dict

Both return:
    {"valid": bool, "errors": [str, ...], "name": str | None, "description": str | None}

See README.md for the full list of rules and which ones are judgement calls.
"""

import os
import re

BOM = "\ufeff"
MAX_NAME_LEN = 64
MAX_DESCRIPTION_LEN = 1024
# lowercase words separated by single hyphens; no leading/trailing/double hyphen
NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# top-level "key: value" line; key starts with a letter or underscore
KEY_LINE = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*):(?:[ \t]+(.*))?")
DQ_SCALAR = re.compile(r'"((?:[^"\\]|\\.)*)"[ \t]*(?:#.*)?')
SQ_SCALAR = re.compile(r"'((?:[^']|'')*)'[ \t]*(?:#.*)?")
TRAILING_COMMENT = re.compile(r"(?:^|\s+)#.*$")
KNOWN_KEYS = ("name", "description")


def _result(errors, name=None, description=None):
    return {
        "valid": not errors,
        "errors": list(errors),
        "name": name,
        "description": description,
    }


def parse_skill_file(path):
    """Read a SKILL.md file from disk and parse it."""
    if os.path.isdir(path):
        return _result([f"SKILL.md is a directory, not a file: {path}"])
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        return _result([f"cannot read file: {exc}"])
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return _result([f"file is not valid UTF-8: {exc}"])
    return parse_skill_text(text)


def parse_skill_text(text):
    """Parse SKILL.md content already decoded to str."""
    if text.startswith(BOM):
        text = text[len(BOM):]
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")

    if lines[0].rstrip() != "---":
        return _result(["missing opening frontmatter fence: first line must be '---'"])
    close = None
    for i in range(1, len(lines)):
        if lines[i].rstrip() == "---":
            close = i
            break
    if close is None:
        return _result(["missing closing frontmatter fence: no '---' line ends the frontmatter"])

    errors = []
    values = _parse_frontmatter(lines[1:close], errors)
    body = "\n".join(lines[close + 1:])

    name = description = None

    if "name" not in values:
        errors.append("missing required field: name")
    elif values["name"] is not None:
        name = values["name"].strip()
        if not name:
            errors.append("name must not be empty")
        else:
            if len(name) > MAX_NAME_LEN:
                errors.append(f"name exceeds {MAX_NAME_LEN} characters (got {len(name)})")
            if not NAME_PATTERN.fullmatch(name):
                errors.append("name must use only lowercase letters, digits and single hyphens")

    if "description" not in values:
        errors.append("missing required field: description")
    elif values["description"] is not None:
        description = values["description"].strip()
        if not description:
            errors.append("description must not be empty")
        elif len(description) > MAX_DESCRIPTION_LEN:
            errors.append(
                f"description exceeds {MAX_DESCRIPTION_LEN} characters (got {len(description)})"
            )

    if not body.strip():
        errors.append("body is empty: SKILL.md needs instructions after the frontmatter")

    return _result(errors, name, description)


def _parse_frontmatter(lines, errors):
    """Return {key: value-or-None} for KNOWN_KEYS present in the block.

    None means the key was present but its value was rejected (error appended).
    Unknown keys are checked for structure and duplicates only.
    """
    values = {}
    seen = set()
    i = 0
    while i < len(lines):
        line = lines[i]
        lineno = i + 2  # the opening fence is file line 1
        i += 1
        if not line.strip() or line.startswith("#"):
            continue
        if line[0] in " \t":
            errors.append(f"line {lineno}: indented line with no owning key")
            continue
        m = KEY_LINE.fullmatch(line)
        if not m:
            errors.append(f"line {lineno}: malformed frontmatter line {line!r}")
            continue
        # continuation lines: indented, or blank (blank lines may sit inside block scalars)
        start = i
        while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t"):
            i += 1
        cont = lines[start:i]
        key = m.group(1)
        if key in seen:
            errors.append(f"line {lineno}: duplicate key: {key}")
            continue
        seen.add(key)
        if key not in KNOWN_KEYS:
            continue
        value, err = _scalar_value(key, (m.group(2) or "").strip(), cont)
        if err:
            errors.append(f"line {lineno}: {err}")
        values[key] = value
    return values


def _scalar_value(key, rest, cont):
    """Return (value, error). Only called for KNOWN_KEYS."""
    if rest[:1] in ("|", ">"):
        return _block_scalar(rest, cont)

    has_cont = any(c.strip() for c in cont)
    if rest.startswith('"'):
        if has_cont:
            return None, f"{key}: continuation lines after a quoted value are not supported"
        m = DQ_SCALAR.fullmatch(rest)
        if not m:
            return None, f"{key}: unterminated or malformed double-quoted value"
        return re.sub(r"\\(.)", r"\1", m.group(1)), None

    if rest.startswith("'"):
        if has_cont:
            return None, f"{key}: continuation lines after a quoted value are not supported"
        m = SQ_SCALAR.fullmatch(rest)
        if not m:
            return None, f"{key}: unterminated or malformed single-quoted value"
        return m.group(1).replace("''", "'"), None

    # plain scalar, possibly continued on indented lines (folded with single spaces)
    parts = [rest] + [c.strip() for c in cont if c.strip()]
    parts = [TRAILING_COMMENT.sub("", p).strip() for p in parts]
    text = " ".join(p for p in parts if p)
    if ": " in text or text.endswith(":"):
        return None, f"{key}: unquoted value contains ': ' (YAML mapping indicator); quote the value"
    return text, None


def _block_scalar(header, cont):
    """Parse '|' (literal) or '>' (folded) block scalars with optional '-'/'+' chomping."""
    style = header[0]
    chomp = header[1:]
    if chomp not in ("", "-", "+"):
        return None, f"invalid block scalar header {header!r}"

    indent = None
    raw = []
    for c in cont:
        if not c.strip():
            raw.append("")
            continue
        ind = len(c) - len(c.lstrip(" \t"))
        if indent is None:
            indent = ind
        if ind < indent:
            return None, "block scalar line is less indented than its first line"
        raw.append(c[indent:])

    trailing = 0
    while raw and raw[-1] == "":
        raw.pop()
        trailing += 1
    if not raw:
        return "", None

    if style == "|":
        body = "\n".join(raw)
    else:
        pieces = []
        for line in raw:
            if line == "":
                pieces.append("\n")
            else:
                if pieces and not pieces[-1].endswith("\n"):
                    pieces.append(" ")
                pieces.append(line)
        body = "".join(pieces)

    if chomp == "+":
        return body + "\n" * (trailing + 1), None
    if chomp == "-":
        return body, None
    return body + "\n", None
