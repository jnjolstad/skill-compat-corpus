# skill-compat-corpus

A corpus of tricky `SKILL.md` files with expected outcomes, a stdlib-only
reference parser, and a runner that checks any parser against the corpus.

## Layout

```
corpus/<NN_case>/SKILL.md        the input (18_ is a directory tree, see below)
corpus/<NN_case>/expected.json   {"outcome", "error_substrings", "name"?, "description"?, "note"}
parser_ref.py                    reference implementation of the rules below
run_corpus.py                    runner: loads a parser by path, prints a table, exit 1 on mismatch
tests/test_corpus.py             unittest suite
```

## Usage

```
python3 run_corpus.py                              # checks parser_ref.py
python3 run_corpus.py --parser path/to/parser.py --func parse_skill_file
python3 -m unittest                                # run from the project root
```

Exit codes: `0` all cases match, `1` at least one mismatch, `2` setup error
(parser or corpus missing/unloadable).

### Parser contract

The parser module must expose a function `parse_skill_file(path) -> dict`
(name configurable with `--func`) returning:

```
{"valid": bool, "errors": [str], "name": str|None, "description": str|None}
```

`expected.json` checks:
- `outcome`: `"valid"` or `"invalid"` (must match `valid`).
- `error_substrings`: each must appear inside at least one error string (case-sensitive).
- `name`, `description`: exact match, required for valid cases.

## Rules (what parser_ref.py enforces)

Frontmatter structure
1. A UTF-8 BOM at the start is ignored. (Rule)
2. CRLF is normalised to LF before parsing. (Rule)
3. The first line must be `---`; otherwise invalid: *missing opening frontmatter fence*.
4. A later line `---` closes the frontmatter; none → invalid: *missing closing frontmatter fence*.
5. Top-level `#` lines are comments. A ` #` after a plain value starts a trailing comment. (Rule)
6. A path named `SKILL.md` that is a directory is invalid: *is a directory*. (Rule — covers the nested `SKILL.md/SKILL.md` mistake.)
7. The file must be readable as UTF-8. (Rule)

Keys and values
8. Keys are `[A-Za-z_][A-Za-z0-9_-]*` followed by `:`. Malformed top-level lines are errors. (Rule)
9. Duplicate keys (any key, known or unknown) are invalid: *duplicate key*. (Rule — YAML itself says "duplicate keys are an error" in strict loaders; many loaders silently keep the last one.)
10. Unknown keys, including nested mappings, are ignored and never invalid. Their contents are not parsed. (Rule — the task requires extra keys to be valid.)
11. Double- and single-quoted values may contain `:`. Single quotes use `''` for an apostrophe; double quotes support `\x` escapes. An unclosed quote is invalid. (Rule)
12. Plain (unquoted) values containing `": "` or ending in `:` are invalid, because YAML treats them as a mapping indicator. (Rule — follows YAML, see judgement call J1.)
13. Indented lines after a plain value continue it; they are folded with single spaces. (Rule)
14. Continuation lines after a *quoted* value are invalid. (Rule — simplification, see J4.)
15. Block scalars `>` (folded) and `|` (literal), with `-` (strip) and `+` (keep) chomping. Default is clip (one trailing newline). (Rule)
16. Name and description are stripped of surrounding whitespace after parsing. (Rule)

Required fields and limits
17. `name` and `description` are required and must be non-empty. (Rule)
18. `name` ≤ 64 characters (65 is invalid). (Rule — from the Agent Skills spec.)
19. `name` must match `[a-z0-9]+(-[a-z0-9]+)*`: lowercase, digits, single hyphens, no leading/trailing hyphen. (Rule + J2.)
20. `description` ≤ 1024 characters. (J3.)
21. Norwegian and other non-ASCII letters are allowed in `description`. (Rule.)
22. The body after the closing fence must contain non-whitespace. (J5.)

## Judgement calls

These are choices, not facts from a spec. Change the expectation and the reference
together if you disagree.

- **J1 – Unquoted `: ` is an error.** Real YAML rejects `description: a: b`. Some
  tools are lenient and accept it. We chose strict because the corpus is about
  compatibility; a lenient parser will fail case 04.
- **J2 – Name pattern.** Lowercase + digits + single hyphens, no leading/trailing
  hyphen. Uppercase is rejected (case 17). Underscores and dots are rejected.
- **J3 – 1024-character description cap.** Chosen as a round limit; not confirmed
  against any specific tool's validator (case 25/26).
- **J4 – No multi-line quoted scalars.** A quoted value must close on its own line,
  and continuation lines after it are an error. YAML allows multi-line quoted scalars;
  we did not implement them.
- **J5 – Empty body is invalid.** A frontmatter-only skill has no instructions, so
  we treat it as invalid (case 20). Some tools would accept it.
- **J6 – Duplicate unknown keys are errors.** The spec only requires known fields;
  we still reject duplicates everywhere (case 19 checks a known key).
- **J7 – Non-ASCII name characters are rejected** by the name pattern (not tested
  directly; the Norwegian case tests the description only).

## Not covered (known limits)

- Flow collections (`[a, b]`, `{a: 1}`) and YAML anchors, tags, or aliases are not parsed.
  Known keys with such values will be treated as plain text.
- Special leading characters in plain scalars (`*`, `&`, `!`, `%`, `@`, `` ` ``) are not rejected.
- Tabs as indentation are accepted as indentation, which YAML forbids.
- Files over a few MB are not handled specially.
- Symlinked `SKILL.md` files are followed, not flagged.

## Adding a case

Create `corpus/NN_name/SKILL.md` and `expected.json`, then run `python3 run_corpus.py`.
Name cases by the rule they exercise.
