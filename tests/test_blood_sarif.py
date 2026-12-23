"""Tests for bin/blood-sarif: Blood JSON diagnostics to SARIF 2.1.0 or GitHub annotations."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "bin/blood-sarif"
FIX = ROOT / "tests/fixtures/blood"


def run_tool(*args, stdin=None):
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        input=stdin,
        capture_output=True,
        text=True,
    )


def sarif(name):
    result = run_tool(str(FIX / name))
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


class SarifOutput(unittest.TestCase):
    def test_check_type_mismatch(self):
        doc = sarif("check-type-mismatch.json")
        self.assertEqual(doc["version"], "2.1.0")
        run = doc["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "blood")
        self.assertEqual([r["id"] for r in run["tool"]["driver"]["rules"]], ["type_mismatch"])
        self.assertEqual(len(run["results"]), 1)
        result = run["results"][0]
        self.assertEqual(result["ruleId"], "type_mismatch")
        self.assertEqual(result["level"], "error")
        self.assertIn("expected `i64`, found `str`", result["message"]["text"])
        location = result["locations"][0]["physicalLocation"]
        self.assertEqual(location["artifactLocation"]["uri"], "main.blood")
        self.assertEqual(location["region"], {"startLine": 4, "startColumn": 18})

    def test_check_load_error(self):
        result = sarif("check-load-error.json")["runs"][0]["results"][0]
        self.assertEqual(result["ruleId"], "old_syntax")
        self.assertIn("`let mut` was removed", result["message"]["text"])
        location = result["locations"][0]["physicalLocation"]
        self.assertEqual(location["artifactLocation"]["uri"], "main.blood")
        self.assertEqual(location["region"], {"startLine": 4, "startColumn": 9})

    def test_lint_warning_dedupes_findings_and_keeps_fix(self):
        run = sarif("lint-warning.json")["runs"][0]
        self.assertEqual(len(run["results"]), 1)
        result = run["results"][0]
        self.assertEqual(result["ruleId"], "unused_local")
        self.assertEqual(result["level"], "warning")
        self.assertIn("local binding `unused` is never read", result["message"]["text"])
        self.assertIn("Fix: remove the binding", result["message"]["text"])
        self.assertEqual(result["locations"][0]["physicalLocation"]["region"], {"startLine": 4, "startColumn": 5})

    def test_lint_dead_code(self):
        run = sarif("lint-dead.json")["runs"][0]
        self.assertEqual([r["ruleId"] for r in run["results"]], ["unused_local", "dead_code", "dead_code", "dead_code"])
        dead = run["results"][1:]
        self.assertTrue(all(r["level"] == "warning" for r in dead))
        self.assertIn("probe.Bad_Name", dead[0]["message"]["text"])
        self.assertEqual(dead[0]["locations"][0]["physicalLocation"]["region"], {"startLine": 3})
        self.assertEqual({r["id"] for r in run["tool"]["driver"]["rules"]}, {"unused_local", "dead_code"})

    def test_test_failure(self):
        run = sarif("test-failure.json")["runs"][0]
        result = run["results"][0]
        self.assertEqual(result["ruleId"], "test_failure")
        self.assertEqual(result["level"], "error")
        self.assertIn("`app.adds` failed", result["message"]["text"])
        self.assertIn("3 != 4", result["message"]["text"])
        region = result["locations"][0]["physicalLocation"]["region"]
        self.assertEqual(region, {"startLine": 6})
        self.assertEqual(result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "main.blood")

    def test_error_envelope(self):
        run = sarif("no-project.json")["runs"][0]
        result = run["results"][0]
        self.assertEqual(result["ruleId"], "no_project")
        self.assertEqual(result["level"], "error")
        self.assertNotIn("locations", result)
        self.assertIn("no Blood workspace or package found", result["message"]["text"])

    def test_passing_test_choice_is_skipped(self):
        payload = {"ok": True, "choices": [{"name": "app.adds", "observation": {"stop": "Complete", "detail": ""}}]}
        result = run_tool(stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["runs"][0]["results"], [])

    def test_refused_test_choice(self):
        payload = {
            "ok": False,
            "choices": [
                {
                    "name": "app.denied",
                    "refusal": "policy blocked",
                    "observation": {"stop": "Failed", "detail": ""},
                }
            ],
        }
        result = run_tool(stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        run = json.loads(result.stdout)["runs"][0]
        self.assertEqual(len(run["results"]), 1)
        self.assertEqual(run["results"][0]["ruleId"], "test_refused")
        self.assertEqual(run["results"][0]["level"], "error")
        self.assertEqual(run["results"][0]["message"]["text"], "test `app.denied` refused: policy blocked")

    def test_findings_only_fallback_includes_fix_and_notes(self):
        payload = {
            "findings": [
                {
                    "rule": "shadowed_name",
                    "severity": "Advice",
                    "message": "local shadows outer binding",
                    "span": {"file": "src/app.blood", "line": 12, "col": 7},
                    "fix": "rename the local",
                    "notes": ["outer binding declared at line 3", "this is fine if intentional"],
                }
            ]
        }
        result = run_tool(stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        run = json.loads(result.stdout)["runs"][0]
        self.assertEqual(len(run["results"]), 1)
        finding = run["results"][0]
        self.assertEqual(finding["ruleId"], "shadowed_name")
        self.assertEqual(finding["level"], "note")
        self.assertEqual(
            finding["message"]["text"],
            "local shadows outer binding\nFix: rename the local\nNote: outer binding declared at line 3\nNote: this is fine if intentional",
        )
        self.assertEqual(
            finding["locations"][0]["physicalLocation"],
            {"artifactLocation": {"uri": "src/app.blood"}, "region": {"startLine": 12, "startColumn": 7}},
        )

    def test_clean_check_has_no_results(self):
        result = run_tool(stdin='{"ok":true,"stage":"check","packages":["app"],"diagnostics":[]}')
        self.assertEqual(result.returncode, 0, result.stderr)
        run = json.loads(result.stdout)["runs"][0]
        self.assertEqual(run["results"], [])
        self.assertEqual(run["tool"]["driver"]["rules"], [])

    def test_root_makes_absolute_paths_relative(self):
        with tempfile.TemporaryDirectory() as d:
            payload = {
                "diagnostics": [
                    {
                        "code": "unused_local",
                        "severity": "Warning",
                        "message": "unused",
                        "span": {"file": str(Path(d) / "pkg" / "main.blood"), "line": 2, "col": 1},
                    }
                ]
            }
            result = run_tool("--root", d, stdin=json.dumps(payload))
            self.assertEqual(result.returncode, 0, result.stderr)
            uri = json.loads(result.stdout)["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            self.assertEqual(uri, "pkg/main.blood")


class GithubOutput(unittest.TestCase):
    def test_warning_annotation(self):
        result = run_tool("--format", "github", str(FIX / "lint-warning.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        line = result.stdout.strip()
        self.assertTrue(line.startswith("::warning file=main.blood,line=4,col=5,title=unused_local::"))
        self.assertIn("%0AFix: remove the binding", line)
        self.assertEqual(len(result.stdout.splitlines()), 1)

    def test_error_without_location(self):
        result = run_tool("--format", "github", str(FIX / "no-project.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        line = result.stdout.strip()
        self.assertTrue(line.startswith("::error title=no_project::"))
        self.assertIn("no Blood workspace", line)

    def test_property_and_message_escaping(self):
        payload = {
            "diagnostics": [
                {
                    "code": "weird:rule,x",
                    "severity": "Advice",
                    "message": "bad 50%\nnext",
                    "span": {"file": "dir/a:b,c%d.blood", "line": 9, "col": 3},
                }
            ]
        }
        result = run_tool("--format", "github", stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        line = result.stdout.strip()
        self.assertTrue(
            line.startswith("::notice file=dir/a%3Ab%2Cc%25d.blood,line=9,col=3,title=weird%3Arule%2Cx::"),
            line,
        )
        self.assertIn("bad 50%25%0Anext", line)


class Cli(unittest.TestCase):
    def test_stdin_and_output_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out.sarif"
            result = run_tool("--output", str(out), stdin=(FIX / "lint-warning.json").read_text())
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertEqual(json.loads(out.read_text())["version"], "2.1.0")

    def test_invalid_json(self):
        result = run_tool(stdin="not json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid JSON", result.stderr)

    def test_empty_input(self):
        result = run_tool(stdin="")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no JSON input", result.stderr)

    def test_unrecognized_json(self):
        result = run_tool(stdin='{"foo": 1}')
        self.assertEqual(result.returncode, 2)
        self.assertIn("unrecognized Blood JSON", result.stderr)

    def test_version(self):
        result = run_tool("--version")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "blood-sarif 0.1.0")


if __name__ == "__main__":
    unittest.main()
