#!/usr/bin/env python3
"""Check a SKILL.md parser against every case in corpus/.

Usage:
    python3 run_corpus.py [--parser PATH] [--func NAME] [--corpus DIR]

Exit codes: 0 = every case matches, 1 = at least one mismatch, 2 = setup error.
"""

import argparse
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PARSER = os.path.join(HERE, "parser_ref.py")
DEFAULT_CORPUS = os.path.join(HERE, "corpus")
DEFAULT_FUNC = "parse_skill_file"
OUTCOMES = ("valid", "invalid")


class SetupError(Exception):
    """The parser or the corpus could not be loaded."""


def load_parser(path, func_name=DEFAULT_FUNC):
    if not os.path.isfile(path):
        raise SetupError(f"parser file not found: {path}")
    spec = importlib.util.spec_from_file_location("skill_parser_under_test", path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - report any import failure as setup error
        raise SetupError(f"parser module failed to import: {exc!r}") from exc
    func = getattr(module, func_name, None)
    if not callable(func):
        raise SetupError(f"{path} has no callable named {func_name!r}")
    return func


def load_cases(corpus_dir):
    if not os.path.isdir(corpus_dir):
        raise SetupError(f"corpus directory not found: {corpus_dir}")
    cases = []
    for name in sorted(os.listdir(corpus_dir)):
        case_dir = os.path.join(corpus_dir, name)
        if not os.path.isdir(case_dir):
            continue
        exp_path = os.path.join(case_dir, "expected.json")
        if not os.path.isfile(exp_path):
            raise SetupError(f"{name}: missing expected.json")
        try:
            with open(exp_path, encoding="utf-8") as fh:
                expected = json.load(fh)
        except json.JSONDecodeError as exc:
            raise SetupError(f"{name}: expected.json is not valid JSON: {exc}") from exc
        if expected.get("outcome") not in OUTCOMES:
            raise SetupError(f"{name}: outcome must be 'valid' or 'invalid'")
        cases.append((name, os.path.join(case_dir, "SKILL.md"), expected))
    if not cases:
        raise SetupError(f"no cases found in {corpus_dir}")
    return cases


def check_case(expected, actual):
    """Return a list of mismatch descriptions; an empty list means the case passes."""
    if not isinstance(actual, dict):
        return [f"parser returned {type(actual).__name__}, expected a dict"]
    problems = []
    want_valid = expected["outcome"] == "valid"
    got_valid = bool(actual.get("valid"))
    if got_valid != want_valid:
        got = "valid" if got_valid else "invalid"
        problems.append(f"expected {expected['outcome']}, parser said {got}")
    errors = actual.get("errors") or []
    for sub in expected.get("error_substrings", []):
        if not any(sub in err for err in errors):
            problems.append(f"no error contains {sub!r}")
    if want_valid:
        if actual.get("name") != expected.get("name"):
            problems.append(f"name {actual.get('name')!r} != {expected.get('name')!r}")
        if actual.get("description") != expected.get("description"):
            problems.append(
                f"description {actual.get('description')!r} != {expected.get('description')!r}"
            )
    return problems


def run(corpus_dir, parser_path, func_name=DEFAULT_FUNC):
    """Run every case; return a list of result dicts (one per case)."""
    func = load_parser(parser_path, func_name)
    results = []
    for name, skill_path, expected in load_cases(corpus_dir):
        try:
            actual = func(skill_path)
            problems = check_case(expected, actual)
        except Exception as exc:  # noqa: BLE001 - a crash is a mismatch, not a runner crash
            actual = None
            problems = [f"parser raised {type(exc).__name__}: {exc}"]
        results.append({
            "case": name,
            "expected": expected,
            "actual": actual,
            "problems": problems,
            "ok": not problems,
        })
    return results


def _actual_outcome(actual):
    if not isinstance(actual, dict):
        return "-"
    return "valid" if actual.get("valid") else "invalid"


def format_table(results):
    headers = ("CASE", "EXPECTED", "ACTUAL", "RESULT")
    rows = [
        (r["case"], r["expected"]["outcome"], _actual_outcome(r["actual"]), "PASS" if r["ok"] else "FAIL")
        for r in results
    ]
    widths = [max(len(str(row[i])) for row in rows + [headers]) for i in range(4)]
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    lines = [fmt.format(*headers), fmt.format(*("-" * w for w in widths))]
    lines += [fmt.format(*row) for row in rows]
    for r in results:
        for problem in r["problems"]:
            lines.append(f"  ! {r['case']}: {problem}")
    passed = sum(1 for r in results if r["ok"])
    lines.append("")
    lines.append(f"{passed}/{len(results)} cases match")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run a SKILL.md parser against the corpus.")
    ap.add_argument("--parser", default=DEFAULT_PARSER, help="path to the parser module")
    ap.add_argument("--func", default=DEFAULT_FUNC, help="function name taking a SKILL.md path")
    ap.add_argument("--corpus", default=DEFAULT_CORPUS, help="corpus directory")
    args = ap.parse_args(argv)
    try:
        results = run(args.corpus, args.parser, args.func)
    except SetupError as exc:
        print(f"setup error: {exc}", file=sys.stderr)
        return 2
    print(format_table(results))
    return 1 if any(not r["ok"] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
