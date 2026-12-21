"""CLI tests: exit codes, stderr discipline, JSON output."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from sisa.cli import main

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Cli(unittest.TestCase):
    def test_parse(self):
        code, out, _ = run_cli("parse", "€1.234,56")
        self.assertEqual(code, 0)
        self.assertIn("€1,234.56", out)
        self.assertIn("123456", out)

    def test_parse_json(self):
        code, out, _ = run_cli("parse", "$1,234.56", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out),
                         {"minor": 123456, "currency": "USD",
                          "formatted": "$1,234.56"})

    def test_ambiguous_exits_2_without_traceback(self):
        code, out, err = run_cli("parse", "1.200")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("error:"))
        self.assertNotIn("Traceback", err)

    def test_allocate(self):
        code, out, _ = run_cli("allocate", "$100.00", "1", "1", "1", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["shares_minor"], [3334, 3333, 3333])

    def test_allocate_bad_weight_exits_2(self):
        code, _, err = run_cli("allocate", "$100.00", "0", "0")
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_split_example_file(self):
        code, out, _ = run_cli("split", os.path.join(REPO, "examples", "bill.json"))
        self.assertEqual(code, 0)
        self.assertIn("TOTAL", out)
        self.assertIn("$81.94", out)

    def test_split_missing_and_malformed_files(self):
        code, _, err = run_cli("split", "/nonexistent/bill.json")
        self.assertEqual(code, 2)
        self.assertIn("error:", err)
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            handle.write("{not json")
            path = handle.name
        try:
            code, _, err = run_cli("split", path)
            self.assertEqual(code, 2)
            self.assertIn("not valid JSON", err)
        finally:
            os.unlink(path)

    def test_module_entry_point_from_clean_interpreter(self):
        proc = subprocess.run(
            [sys.executable, "-m", "sisa", "parse", "1 234,56 EUR"],
            cwd=REPO, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("€1,234.56", proc.stdout)


if __name__ == "__main__":
    unittest.main()
