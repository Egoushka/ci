"""Fast tier of Egoushka/ci: python3 -m unittest discover -s tests (stdlib only, no network)."""
import json, os, re, subprocess, sys, tempfile, tomllib, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests/fixtures"
STACKS = ["dotnet", "node", "go", "python", "rust"]


def run(*cmd, cwd=None, env=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})})


def step_script(workflow, step_id):
    """The `run: |` body of the step with this id, dedented (the workflows are not parsed as YAML: stdlib only)."""
    lines = (ROOT / f".github/workflows/{workflow}.yml").read_text().split("\n")
    i = next(n for n, l in enumerate(lines) if l.strip() == f"id: {step_id}")
    j = next(n for n in range(i, len(lines)) if lines[n].strip() == "run: |")
    indent = len(lines[j]) - len(lines[j].lstrip()) + 2
    body = []
    for l in lines[j + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) < indent:
            break
        body.append(l[indent:])
    return "\n".join(body)


class StacksAreReusableInputs(unittest.TestCase):
    def test_every_stack_toml_parses_and_has_units(self):
        for s in STACKS:
            d = tomllib.loads((ROOT / f"stacks/{s}.toml").read_text())
            self.assertTrue(d["unit"], s)
            for u in d["unit"]:
                self.assertTrue({"id", "lang", "run", "covers", "harness", "pure"} <= set(u), (s, u.get("id")))

    def test_every_placeholder_is_a_declared_var(self):
        for s in STACKS:
            d = tomllib.loads((ROOT / f"stacks/{s}.toml").read_text())
            text = json.dumps([d.get("setup", {}), d["unit"]])
            for ph in set(re.findall(r"\{(\w+)\}", text)):
                self.assertIn(ph, d["vars"], f"{s}: {{{ph}}}")

    def test_reusable_passes_only_declared_vars(self):
        for s in STACKS:
            d = tomllib.loads((ROOT / f"stacks/{s}.toml").read_text())
            wf = (ROOT / f".github/workflows/{s}.yml").read_text()
            passed = set(re.findall(r"ci-run\" run \w+ --dir \.(.*)", wf)[0].split(" --var ")[1:]) if "--var" in wf else set()
            for p in passed:
                self.assertIn(p.split("=")[0], d["vars"], f"{s}: --var {p}")

    def test_unknown_var_is_refused(self):
        r = run(str(ROOT / "bin/ci-run"), "units", "go", "--var", "nope=1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no var nope", r.stderr)

    def test_override_reaches_the_unit(self):
        r = run(str(ROOT / "bin/ci-run"), "units", "go", "--var", "test_args=-race")
        units = json.loads(r.stdout)["units"]
        self.assertEqual(units[1]["run"], "go test -race ./...")

    def test_run_fails_fast_and_reports(self):
        with tempfile.TemporaryDirectory() as d:
            r = run(str(ROOT / "bin/ci-run"), "run", "node", "--dir", d, "--var", "install_command=true", "--var", "test_command=false", "--var", "build_command=echo built")
            self.assertEqual(r.returncode, 1)
            self.assertIn("unit node/test FAIL", r.stdout)
            self.assertNotIn("built", r.stdout)

    def test_run_passes(self):
        with tempfile.TemporaryDirectory() as d:
            r = run(str(ROOT / "bin/ci-run"), "run", "node", "--dir", d, "--var", "install_command=true", "--var", "test_command=true", "--var", "build_command=true")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Scope(unittest.TestCase):
    def repo(self, files):
        d = tempfile.mkdtemp()
        g = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
        g("init", "-q", "-b", "main")
        (Path(d) / "base").write_text("x"); g("add", "."); g("commit", "-qm", "base")
        for f in files:
            (Path(d) / f).parent.mkdir(parents=True, exist_ok=True); (Path(d) / f).write_text("y")
        g("add", "."); g("commit", "-qm", "change")
        return d

    def scope(self, d, paths, event="pull_request"):
        return run(str(ROOT / "bin/ci-run"), "scope", "--paths", paths, "--event", event, "--base-ref", "HEAD", cwd=d).stdout.strip()

    def test_match_nomatch_and_empty(self):
        d = self.repo(["src/app/main.go"])
        self.assertEqual(self.scope(d, "src/*"), "run=true")        # `*` crosses `/`
        self.assertEqual(self.scope(d, "docs/*\n*.md"), "run=false")
        self.assertEqual(self.scope(d, ""), "run=true")
        self.assertEqual(self.scope(d, "docs/*", event="push"), "run=true")


class Classify(unittest.TestCase):
    def merge(self, name, types="patch,minor", zero="false"):
        sh = step_script("dependabot-automerge", "classify")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            r = run("bash", "-c", sh, env={"COMMITS_FILE": str(FIX / "commits" / name), "UPDATE_TYPES": types, "ALLOW_ZERO_MINOR": zero, "GITHUB_OUTPUT": str(out)})
            self.assertEqual(r.returncode, 0, r.stderr)
            return out.read_text().strip()

    def test_patch_merges(self): self.assertEqual(self.merge("patch.txt"), "merge=true")
    def test_major_held(self): self.assertEqual(self.merge("major.txt"), "merge=false")
    def test_group_with_one_major_held(self): self.assertEqual(self.merge("group-with-major.txt"), "merge=false")
    def test_no_metadata_held(self): self.assertEqual(self.merge("no-metadata.txt"), "merge=false")
    def test_zero_minor_held_unless_allowed(self):
        self.assertEqual(self.merge("zero-minor.txt"), "merge=false")
        self.assertEqual(self.merge("zero-minor.txt", zero="true"), "merge=true")
    def test_update_types_input_narrows(self): self.assertEqual(self.merge("zero-minor.txt", types="patch", zero="true"), "merge=false")


class Adopt(unittest.TestCase):
    def adopt(self, name, *extra):
        return run(str(ROOT / "bin/ci-adopt"), str(FIX / "adopt" / name), "--contract", str(FIX / "contract.toml"), *extra)

    def test_dry_run_changes_nothing(self):
        before = {p: p.read_bytes() for p in (FIX / "adopt").rglob("*") if p.is_file()}
        for n in ("node-plain", "go-copies", "shell-none"):
            self.assertEqual(self.adopt(n).returncode, 0)
        self.assertEqual(before, {p: p.read_bytes() for p in (FIX / "adopt").rglob("*") if p.is_file()})

    def test_write_matches_golden(self):
        for n in ("node-plain", "go-copies", "shell-none"):
            with tempfile.TemporaryDirectory() as d:
                dst = Path(d) / n
                subprocess.run(["cp", "-r", str(FIX / "adopt" / n), str(dst)], check=True)
                r = run(str(ROOT / "bin/ci-adopt"), str(dst), "--contract", str(FIX / "contract.toml"), "--write")
                self.assertEqual(r.returncode, 0, r.stderr)
                got = {p.relative_to(dst): p.read_text() for p in dst.rglob("*") if p.is_file()}
                want = {p.relative_to(FIX / "adopt-expected" / n): p.read_text() for p in (FIX / "adopt-expected" / n).rglob("*") if p.is_file()}
                self.assertEqual(got, want, n)
                again = run(str(ROOT / "bin/ci-adopt"), str(dst), "--contract", str(FIX / "contract.toml"))
                self.assertIn("0 file(s) would change", again.stdout)   # idempotent

    def test_unrelated_workflow_untouched(self):
        self.assertEqual(self.adopt("go-copies").stdout.count("deploy.yml"), 0)


if __name__ == "__main__":
    unittest.main()
