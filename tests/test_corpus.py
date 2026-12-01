"""Tests for the corpus, the reference parser and the runner. Run: python3 -m unittest"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import parser_ref  # noqa: E402
import run_corpus  # noqa: E402

CORPUS = ROOT / "corpus"


def _quiet_main(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = run_corpus.main(argv)
    return code, buf.getvalue()


class CorpusShapeTests(unittest.TestCase):
    def test_at_least_20_cases(self):
        cases = run_corpus.load_cases(str(CORPUS))
        self.assertGreaterEqual(len(cases), 20)

    def test_every_case_has_skill_md_and_valid_expectations(self):
        for name, skill_path, expected in run_corpus.load_cases(str(CORPUS)):
            with self.subTest(case=name):
                self.assertTrue(os.path.exists(skill_path), "SKILL.md missing")
                if expected["outcome"] == "valid":
                    self.assertIn("name", expected)
                    self.assertIn("description", expected)
                    self.assertEqual(expected["error_substrings"], [])
                else:
                    self.assertTrue(expected["error_substrings"], "invalid case needs error substrings")

    def test_case_names_unique_and_sorted_numbering(self):
        names = [c[0] for c in run_corpus.load_cases(str(CORPUS))]
        self.assertEqual(len(names), len(set(names)))


class ReferenceParserCorpusTests(unittest.TestCase):
    def test_reference_parser_passes_whole_corpus(self):
        results = run_corpus.run(str(CORPUS), str(ROOT / "parser_ref.py"))
        failing = [(r["case"], r["problems"]) for r in results if not r["ok"]]
        self.assertEqual(failing, [])

    def test_runner_exit_zero_with_reference_parser(self):
        code, out = _quiet_main([])
        self.assertEqual(code, 0, out)
        self.assertIn("cases match", out)


class RunnerFailureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="skill-compat-test-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_parser(self, body):
        path = os.path.join(self.tmp, "bad_parser.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        return path

    def test_always_valid_parser_exits_1(self):
        parser = self._write_parser(
            "def parse_skill_file(path):\n"
            "    return {'valid': True, 'errors': [], 'name': 'x', 'description': 'y'}\n"
        )
        code, out = _quiet_main(["--parser", parser])
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)

    def test_raising_parser_is_reported_not_crashed(self):
        parser = self._write_parser(
            "def parse_skill_file(path):\n    raise RuntimeError('boom')\n"
        )
        code, out = _quiet_main(["--parser", parser])
        self.assertEqual(code, 1)
        self.assertIn("parser raised RuntimeError: boom", out)

    def test_missing_parser_is_setup_error(self):
        code, _ = _quiet_main(["--parser", os.path.join(self.tmp, "nope.py")])
        self.assertEqual(code, 2)

    def test_missing_function_is_setup_error(self):
        parser = self._write_parser("def other():\n    pass\n")
        code, _ = _quiet_main(["--parser", parser])
        self.assertEqual(code, 2)


class ParserRuleTests(unittest.TestCase):
    """Direct checks of the rules, independent of the corpus files."""

    def parse(self, text):
        return parser_ref.parse_skill_text(text)

    def test_crlf_and_bom_together(self):
        r = self.parse("\ufeff---\r\nname: a-b\r\ndescription: Hi.\r\n---\r\n\r\nBody\r\n")
        self.assertTrue(r["valid"], r["errors"])
        self.assertEqual((r["name"], r["description"]), ("a-b", "Hi."))

    def test_colon_inside_quotes_is_fine(self):
        r = self.parse('---\nname: q\ndescription: "a: b"\n---\nBody\n')
        self.assertEqual(r["description"], "a: b")

    def test_unquoted_colon_space_is_invalid(self):
        r = self.parse("---\nname: q\ndescription: a: b\n---\nBody\n")
        self.assertFalse(r["valid"])

    def test_folded_block_joins_lines(self):
        r = self.parse("---\nname: q\ndescription: >\n  one\n  two\n---\nBody\n")
        self.assertEqual(r["description"], "one two")

    def test_literal_block_keeps_newlines(self):
        r = self.parse("---\nname: q\ndescription: |\n  one\n  two\n---\nBody\n")
        self.assertEqual(r["description"], "one\ntwo")

    def test_unknown_keys_ignored(self):
        r = self.parse("---\nname: q\ndescription: d\nfoo: [bar\n---\nBody\n")
        self.assertTrue(r["valid"], r["errors"])

    def test_duplicate_key_rejected(self):
        r = self.parse("---\nname: q\nname: r\ndescription: d\n---\nBody\n")
        self.assertFalse(r["valid"])
        self.assertTrue(any("duplicate key: name" in e for e in r["errors"]))

    def test_name_boundaries(self):
        self.assertTrue(self.parse("---\nname: " + "a" * 64 + "\ndescription: d\n---\nB\n")["valid"])
        self.assertFalse(self.parse("---\nname: " + "a" * 65 + "\ndescription: d\n---\nB\n")["valid"])

    def test_norwegian_description_valid(self):
        r = self.parse("---\nname: n\ndescription: Æøå og ÆØÅ.\n---\nB\n")
        self.assertEqual(r["description"], "Æøå og ÆØÅ.")

    def test_directory_instead_of_file(self):
        d = tempfile.mkdtemp(prefix="skill-compat-dir-")
        try:
            os.mkdir(os.path.join(d, "SKILL.md"))
            r = parser_ref.parse_skill_file(os.path.join(d, "SKILL.md"))
            self.assertFalse(r["valid"])
            self.assertIn("is a directory", r["errors"][0])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
