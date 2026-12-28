import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from fleet.cli import EXIT_CLEAN, EXIT_FINDINGS, EXIT_INPUT_ERROR, main

HERE = Path(__file__).resolve().parent.parent
SAMPLE = str(HERE / "samples" / "estate.json")


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


def clean_estate():
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(
        {
            "targets": [
                {"name": "web-01", "availability_domain": "AD-1"},
                {"name": "web-02", "availability_domain": "AD-2"},
            ],
            "runbooks": [
                {
                    "name": "patch",
                    "rollback": True,
                    "approval_required": True,
                    "steps": [{"name": "apply", "destructive": True}],
                }
            ],
            "fleets": [
                {
                    "name": "prod-web",
                    "environment": "PRODUCTION",
                    "credential": True,
                    "runbook": "patch",
                    "schedule": "0 2 * * 6",
                    "targets": ["web-01", "web-02"],
                }
            ],
        },
        handle,
    )
    handle.close()
    return handle.name


class SampleRunTests(unittest.TestCase):
    def test_the_sample_exits_two_on_high(self):
        code, out, _ = run(SAMPLE, "--fail-on", "high")
        self.assertEqual(code, EXIT_FINDINGS)
        self.assertIn("FLT001", out)

    def test_the_sample_exits_zero_without_a_gate(self):
        code, out, _ = run(SAMPLE)
        self.assertEqual(code, EXIT_CLEAN)
        self.assertIn("9 finding(s)", out)

    def test_the_table_lists_every_fleet(self):
        _, out, _ = run(SAMPLE)
        for name in ("prod-web", "prod-app", "prod-db", "batch", "sandbox"):
            self.assertIn(name, out)

    def test_the_table_names_the_undefined_runbook(self):
        _, out, _ = run(SAMPLE)
        self.assertIn("patch-windows (not defined)", out)

    def test_the_table_lists_unmanaged_targets(self):
        _, out, _ = run(SAMPLE)
        self.assertIn("unmanaged targets: spare-01", out)

    def test_json_output_parses(self):
        _, out, _ = run(SAMPLE, "--json")
        payload = json.loads(out)
        self.assertEqual(payload["counts"]["high"], 3)
        self.assertEqual(payload["fleets"][0]["fleet"], "prod-web")

    def test_a_clean_estate_exits_zero_with_a_gate(self):
        code, out, _ = run(clean_estate(), "--fail-on", "low")
        self.assertEqual(code, EXIT_CLEAN)
        self.assertIn("no findings", out)


class ErrorTests(unittest.TestCase):
    def test_a_missing_file_exits_one(self):
        code, _, err = run("/tmp/definitely-not-here-estate.json")
        self.assertEqual(code, EXIT_INPUT_ERROR)
        self.assertIn("error:", err)

    def test_invalid_json_exits_one(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write("{not json")
        handle.close()
        code, _, err = run(handle.name)
        self.assertEqual(code, EXIT_INPUT_ERROR)
        self.assertIn("not valid JSON", err)


if __name__ == "__main__":
    unittest.main()
