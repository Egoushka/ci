"""The tag check comes before anything a release builds or publishes, and everything after it takes its commit."""
import os, re, stat, subprocess, tempfile, unittest
from pathlib import Path

from test_ci import ROOT
from test_release import RELEASE_KINDS

# A step that leaves something behind which a rerun cannot take back or replace.
PUBLISHES = ["actions/attest@", "dotnet nuget push", "pypa/gh-action-pypi-publish@", "actions/release-publish"]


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


def jobs_of(kind):
    """{job name: its lines} of a workflow, in file order."""
    body = (ROOT / f".github/workflows/{kind}.yml").read_text().split("\njobs:\n", 1)[1]
    jobs, name = {}, None
    for line in body.split("\n"):
        m = re.match(r"  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            name = m.group(1)
            jobs[name] = ""
        elif name:
            jobs[name] += line + "\n"
    return jobs


class Stub(unittest.TestCase):
    """A stand-in `gh` that knows the branches and at most one tag, v1.2.3, and records every call."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.log = self.dir / "calls"
        self.log.touch()

    def run_step(self, script, tag_at, cwd=None, branches=(), **env):
        tags = "echo refs/tags/v1.2.3" if tag_at else ":"
        answer = f'echo {tag_at}' if tag_at else 'echo "HTTP 422" >&2; exit 1'
        listed = "".join(f"echo refs/heads/{b}; " for b in branches) or ":"
        gh = self.dir / "gh"
        gh.write_text('#!/bin/sh\n'
                      f'echo "$*" >> "{self.log}"\n'
                      'case "$*" in\n'
                      f'  "api repos/o/r/git/matching-refs/heads/v1.2.3 --jq .[].ref") {listed} ;;\n'
                      f'  "api repos/o/r/git/matching-refs/tags/v1.2.3 --jq .[].ref") {tags} ;;\n'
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
    def pick(self, kind, tag, dry="false", tag_at="aaaa", branches=(), ref_name="main", sha="head"):
        out = self.dir / "out"
        out.unlink(missing_ok=True)
        r = self.run_step(script_in(f".github/workflows/{kind}.yml", "source"), tag_at, branches=branches,
                          TAG=tag, DRY_RUN=dry, GITHUB_SHA=sha, GITHUB_REF_NAME=ref_name)
        self.said = r.stdout
        return r.returncode, out.read_text().strip() if out.exists() else ""

    def refused(self, **kw):
        for k in RELEASE_KINDS:
            code, out = self.pick(k, **kw)
            self.assertNotEqual(code, 0, k)
            self.assertEqual(out, "", k)

    def test_a_named_or_pushed_tag_gives_its_commit(self):
        for k in RELEASE_KINDS:
            self.assertEqual(self.pick(k, "v1.2.3", ref_name="v1.2.3", sha="aaaa"), (0, "sha=aaaa\ntagged=true"), k)
            self.assertEqual(self.pick(k, "", ref_name="v1.2.3", sha="aaaa"), (0, "sha=aaaa\ntagged=true"), k)

    def test_a_missing_tag_stops(self):
        self.refused(tag="v1.2.3", sha="aaaa", tag_at="")

    def test_a_branch_named_like_the_tag_stops(self):
        self.refused(tag="v1.2.3", sha="aaaa", branches=["v1.2.3"])
        self.refused(tag="", ref_name="v1.2.3", sha="aaaa", branches=["v1.2.3"])

    def test_a_branch_that_only_starts_like_the_tag_does_not_stop(self):
        self.assertEqual(self.pick("release-nuget", "v1.2.3", sha="aaaa", branches=["v1.2.3-notes"]), (0, "sha=aaaa\ntagged=true"))

    def test_a_run_that_is_not_on_the_commit_of_the_tag_stops(self):
        self.refused(tag="", ref_name="v1.2.3", sha="bbbb")
        self.refused(tag="v1.2.3", ref_name="main", sha="bbbb")

    def test_a_run_on_something_that_is_no_version_tag_stops(self):
        self.refused(tag="", ref_name="main")

    def test_a_dry_run_checks_the_tag_and_publishes_nothing(self):
        for k in RELEASE_KINDS:
            got = self.pick(k, "v1.2.3", dry="true", sha="aaaa")
            self.assertEqual(got, (0, "sha=aaaa\ntagged=true"), k)
            self.assertNotIn("::warning::", self.said, k)
        self.refused(tag="v1.2.3", dry="true", sha="bbbb")
        self.refused(tag="v1.2.3", dry="true", sha="aaaa", branches=["v1.2.3"])
        self.refused(tag="", dry="true", ref_name="main")
        for k in RELEASE_KINDS:
            # Before the tag exists a dry run builds the commit it is on, and says that a release needs the tag.
            got = self.pick(k, "v1.2.3", dry="true", tag_at="")
            self.assertEqual(got, (0, "sha=head\ntagged=false"), k)
            self.assertIn("::warning::there is no tag v1.2.3 yet", self.said, k)
            for name, text in jobs_of(k).items():
                for step in re.split(r"^      - ", text, flags=re.M):
                    if any(p in step for p in PUBLISHES):
                        # Skipped by the step, by its job, or by an input that a dry run sets to "do not publish".
                        self.assertRegex(step + text.split("    steps:")[0],
                                         r"!inputs\.dry-run|dry-run: \$\{\{ inputs\.dry-run|steps\.want\.outputs\.push == 'true'", (k, name))
        r = self.run_step(script_in(".github/workflows/release-nuget.yml", "want"), "", DRY_RUN="true",
                          NUGET_USER="someone", HAS_KEY="true")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("push=false", (self.dir / "out").read_text().split()[-1])


def checks_again():
    """The step that reads the tag again, from every job that has it."""
    return [(k, name, script) for k in RELEASE_KINDS for name, text in jobs_of(k).items() if "- id: still" in text
            for script in [script_in(f".github/workflows/{k}.yml", "still")]]


class Again(Stub):
    def test_every_copy_is_the_same_and_stops_on_a_moved_or_missing_tag(self):
        found = checks_again()
        self.assertEqual(len({s for _, _, s in found}), 1)
        script = found[0][2]
        for tag_at, ok in (("aaaa", True), ("bbbb", False), ("", False)):
            r = self.run_step(script, tag_at, TAG="v1.2.3", SHA="aaaa")
            self.assertEqual(r.returncode == 0, ok, (tag_at, r.stderr))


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
    def test_the_tag_check_is_the_first_job_and_every_other_job_needs_it(self):
        for k in RELEASE_KINDS:
            jobs = jobs_of(k)
            self.assertEqual(list(jobs)[0], "source", k)
            self.assertNotIn("needs:", jobs.pop("source"), k)
            for name, text in jobs.items():
                needs = re.search(r"^    needs: (.+)$", text, flags=re.M)
                self.assertTrue(needs and re.search(r"\bsource\b", needs.group(1)), (k, name))
                # A status function would let a job run after the tag check failed.
                self.assertNotRegex(text, r"(always|failure|cancelled)\(\)", (k, name))

    def test_every_checkout_takes_the_commit_of_the_tag_check(self):
        for k in RELEASE_KINDS:
            text = (ROOT / f".github/workflows/{k}.yml").read_text()
            refs = [r for r in re.findall(r"^\s+ref: (.+)$", text, flags=re.M) if "inputs.ci-ref" not in r]
            self.assertTrue(refs, k)
            self.assertEqual(set(refs), {"${{ needs.source.outputs.sha }}"}, k)
            ours = [s for s in re.split(r"^      - ", text, flags=re.M) if "uses: actions/checkout@" in s]
            for step in ours:
                self.assertRegex(step, r"\n          ref: ", k)

    def test_the_tag_is_read_again_before_anything_is_published(self):
        for k in RELEASE_KINDS:
            for name, text in jobs_of(k).items():
                at = [text.index(p) for p in PUBLISHES if p in text]
                if at:
                    self.assertIn("- id: still", text, (k, name))
                    self.assertLess(text.index("- id: still"), min(at), (k, name))


if __name__ == "__main__":
    unittest.main()
