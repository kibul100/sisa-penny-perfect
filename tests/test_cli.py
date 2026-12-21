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
        # Golden output: the README and demo page print this table
        # verbatim, so any drift fails here instead of in front of a
        # judge.
        code, out, _ = run_cli("split", os.path.join(REPO, "examples", "bill.json"))
        self.assertEqual(code, 0)
        self.assertEqual(out, (
            "Person  Subtotal  Discount    Tax    Tip   Total\n"
            "Ana       $26.83    -$2.68  $2.14  $3.62  $29.91\n"
            "Ben       $24.58    -$2.46  $1.96  $3.32  $27.40\n"
            "Citra     $22.09    -$2.21  $1.77  $2.98  $24.63\n"
            "TOTAL     $73.50    -$7.35  $5.87  $9.92  $81.94\n"
        ))

    def test_split_json(self):
        code, out, _ = run_cli(
            "split", os.path.join(REPO, "examples", "bill.json"), "--json")
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assertEqual(result["grand_total"],
                         {"minor": 8194, "formatted": "$81.94"})
        self.assertEqual(sum(p["total"] for p in result["people"]), 8194)

    def test_hostile_bill_document_exits_2(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            handle.write('{"participants": ["Ana"], "items": '
                         '[{"name": "X", "price": ' + "1" * 5000 + "}]}")
            path = handle.name
        try:
            code, _, err = run_cli("split", path)
            self.assertEqual(code, 2)
            self.assertIn("error:", err)
            self.assertNotIn("Traceback", err)
        finally:
            os.unlink(path)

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
