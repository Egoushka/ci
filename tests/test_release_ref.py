"""A release builds the commit its tag names, not a branch of the same name."""
import os, re, stat, subprocess, tempfile, unittest
from pathlib import Path

from test_ci import ROOT
from test_release import RELEASE_KINDS

BUILDS_FIRST = ["release-binary-rust", "release-binary-go", "release-binary-dotnet", "release-python"]


def script_in(path, step_id):
    """The `run: |` body of a step of a workflow or action, dedented."""
    lines = (ROOT / path).read_text().split("\n")
    i = next(n for n, l in enumerate(lines) if l.strip() == f"- id: {step_id}")
    j = next(n for n in range(i, len(lines)) if lines[n].strip() == "run: |")
    indent = len(lines[j]) - len(lines[j].lstrip()) + 2
    body = []
    for l in lines[j + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) < indent:
            break
        body.append(l[indent:])
    return "\n".join(body)


class Stub(unittest.TestCase):
    """A stand-in `gh` that knows one tag, v1.2.3, and records every call."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.log = self.dir / "calls"
        self.log.touch()

    def run_step(self, script, tag_at, cwd=None, **env):
        answer = f'echo {tag_at}' if tag_at else 'echo "HTTP 422" >&2; exit 1'
        gh = self.dir / "gh"
        gh.write_text('#!/bin/sh\n'
                      f'echo "$*" >> "{self.log}"\n'
                      'case "$*" in\n'
                      f'  "api repos/o/r/commits/refs/tags/v1.2.3 --jq .sha") {answer} ;;\n'
                      '  "release view v1.2.3") exit 1 ;;\n'
                      'esac\n')
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        full = dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}", GITHUB_REPOSITORY="o/r", GH_REPO="o/r",
                    GITHUB_OUTPUT=str(self.dir / "out"), GITHUB_STEP_SUMMARY=str(self.dir / "summary"),
                    RUNNER_TEMP=str(self.dir), **env)
        return subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=cwd, env=full, capture_output=True, text=True)

    def calls(self):
        return self.log.read_text()


class Source(Stub):
    def pick(self, kind, tag, dry="false", tag_at="aaaa"):
        r = self.run_step(script_in(f".github/workflows/{kind}.yml", "source"), tag_at,
                          TAG=tag, DRY_RUN=dry, GITHUB_SHA="pushed")
        out = self.dir / "out"
        return r.returncode, out.read_text().strip() if out.exists() else ""

    def test_a_named_tag_is_read_as_a_tag(self):
        for k in BUILDS_FIRST:
            (self.dir / "out").unlink(missing_ok=True)
            self.assertEqual(self.pick(k, "v1.2.3"), (0, "sha=aaaa"), k)
        self.assertIn("commits/refs/tags/v1.2.3", self.calls())

    def test_a_pushed_tag_and_a_dry_run_build_the_commit_of_the_run(self):
        for tag, dry in (("", "false"), ("v1.2.3", "true")):
            (self.dir / "out").unlink(missing_ok=True)
            self.assertEqual(self.pick("release-binary-rust", tag, dry), (0, "sha=pushed"))
        self.assertEqual(self.calls(), "")

    def test_a_tag_that_does_not_exist_stops_the_run(self):
        code, out = self.pick("release-binary-rust", "v1.2.3", tag_at="")
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")


class Publish(Stub):
    def publish(self, tag_at):
        repo = Path(tempfile.mkdtemp())
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a],
                                        cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "one")
        self.built = git("rev-parse", "HEAD")
        script = script_in(".github/actions/release-publish/action.yml", "publish")
        return self.run_step(script, self.built if tag_at == "built" else tag_at, cwd=repo,
                             TAG="v1.2.3", DIR="", DRY_RUN="false", TOOL=str(ROOT / "bin/release-tool"))

    def writes(self):
        return [l for l in self.calls().splitlines() if re.match(r"release (create|edit|upload)\b", l)]

    def test_the_tag_on_the_built_commit_is_released(self):
        r = self.publish("built")
        self.assertEqual([w.split()[:3] for w in self.writes()], [["release", "create", "v1.2.3"]], r.stderr)

    def test_a_tag_off_the_built_commit_creates_and_uploads_nothing(self):
        for tag_at in ("f" * 40, ""):
            self.log.write_text("")
            r = self.publish(tag_at)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertEqual(self.writes(), [])


class Workflows(unittest.TestCase):
    def test_no_release_checks_a_tag_out_by_its_bare_name(self):
        for k in RELEASE_KINDS:
            text = (ROOT / f".github/workflows/{k}.yml").read_text()
            refs = [r for r in re.findall(r"^\s+ref: (.+)$", text, flags=re.M) if "inputs.ci-ref" not in r]
            self.assertTrue(refs, k)
            for r in refs:
                if k in BUILDS_FIRST:
                    self.assertEqual(r, "${{ needs.source.outputs.sha }}", k)
                else:
                    self.assertIn("format('refs/tags/{0}', inputs.tag)", r, k)

    def test_every_job_that_checks_out_waits_for_the_commit(self):
        for k in BUILDS_FIRST:
            text = (ROOT / f".github/workflows/{k}.yml").read_text()
            self.assertIn("\n  build:\n    needs: source\n", text, k)
            self.assertIn("needs: [source, build]", text, k)


if __name__ == "__main__":
    unittest.main()
