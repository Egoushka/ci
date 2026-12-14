"""Release and outsider reusables: inputs, pinning, concurrency groups, install.sh, release notes, the outsider runner."""
import hashlib, os, re, shutil, stat, subprocess, tempfile, unittest
from pathlib import Path

from test_ci import ROOT, run, step_script

TOOL = str(ROOT / "bin/release-tool")
WORKFLOWS = ROOT / ".github/workflows"
RELEASE_KINDS = ["release-binary-rust", "release-binary-go", "release-binary-dotnet", "release-nuget", "release-python",
                 "release-files", "release-notes"]
EXPECTED_INPUTS = {
    "release-binary-rust": {"binary", "package", "features", "targets", "working-directory"},
    "release-binary-go": {"binary", "package", "version-var", "working-directory"},
    "release-binary-dotnet": {"binary", "project", "runtimes"},
    "release-nuget": {"projects", "nuget-user"},
    "release-python": {"python-version", "pypi", "working-directory"},
    "release-files": {"name", "include", "working-directory"},
    "release-notes": set(),
    "outsider": {"script", "timeout-minutes", "runs-on", "container"},
}


def call_inputs(name):
    """Input names under workflow_call.inputs and the default of each (workflows are not parsed as YAML: stdlib only)."""
    lines = (WORKFLOWS / f"{name}.yml").read_text().split("\n")
    start = lines.index("    inputs:")
    found, current = {}, None
    for l in lines[start + 1:]:
        if re.match(r"^    \S", l):
            break
        m = re.match(r"^      ([a-z][a-z-]*):\s*$", l)
        if m:
            current = m.group(1)
            found[current] = None
        d = re.match(r"^        default:\s*(.*)$", l)
        if d and current:
            found[current] = d.group(1).strip().strip("'\"")
    return found


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class ReleaseWorkflowContract(unittest.TestCase):
    def test_every_kind_takes_tag_and_dry_run(self):
        for k in RELEASE_KINDS:
            ins = call_inputs(k)
            self.assertIn("tag", ins, k)
            self.assertIn("dry-run", ins, k)
            self.assertEqual(ins["dry-run"], "false", k)
            self.assertEqual(ins["tag"], "", k)

    def test_kind_specific_inputs(self):
        for k, want in EXPECTED_INPUTS.items():
            self.assertTrue(want <= set(call_inputs(k)), f"{k}: {want - set(call_inputs(k))}")

    def test_outsider_defaults(self):
        ins = call_inputs("outsider")
        self.assertEqual(ins["script"], ".github/outsider.sh")
        self.assertEqual(ins["runs-on"], "ubuntu-24.04")
        self.assertEqual(ins["container"], "ubuntu:24.04")
        self.assertEqual(ins["timeout-minutes"], "0")
        self.assertIn("skipped:", (WORKFLOWS / "outsider.yml").read_text())

    def test_release_kinds_expose_tag_and_url(self):
        for k in RELEASE_KINDS:
            text = (WORKFLOWS / f"{k}.yml").read_text()
            self.assertRegex(text, r"outputs:\n      tag:", k)
            self.assertIn("release-url:", text, k)

    def test_third_party_actions_are_pinned_to_a_full_sha(self):
        files = list(WORKFLOWS.glob("*.yml")) + list((ROOT / ".github/actions").rglob("action.yml"))
        seen = 0
        for f in files:
            for n, l in enumerate(f.read_text().split("\n"), 1):
                m = re.match(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$", l)
                if not m or m.group(1).startswith(("./", "Egoushka/")):
                    continue
                seen += 1
                self.assertRegex(m.group(1), r"@[0-9a-f]{40}$", f"{f.name}:{n} {m.group(1)}")
                self.assertRegex(m.group(2), r"^\s+# v\d", f"{f.name}:{n} needs the version in a comment")
        self.assertGreater(seen, 10)

    def test_unquoted_descriptions_have_no_colon_space(self):
        files = list(WORKFLOWS.glob("*.yml")) + list((ROOT / ".github/actions").rglob("action.yml"))
        for f in files:
            for n, l in enumerate(f.read_text().split("\n"), 1):
                m = re.match(r"^\s+description:\s+(\S.*)$", l)
                if m and m.group(1)[0] not in "\"'|>":
                    self.assertNotRegex(m.group(1), r": |#", f"{f.name}:{n} breaks YAML; quote it")

    def test_job_concurrency_groups_start_with_reusable(self):
        for k in RELEASE_KINDS + ["outsider"]:
            groups = re.findall(r"^\s{6}group:\s*(\S+)", (WORKFLOWS / f"{k}.yml").read_text(), flags=re.M)
            self.assertTrue(groups, k)
            for g in groups:
                self.assertTrue(g.startswith(f"reusable-{k}-"), f"{k}: {g}")

    def test_publishing_jobs_ask_for_the_permissions_callers_grant(self):
        for k in RELEASE_KINDS:
            text = (WORKFLOWS / f"{k}.yml").read_text()
            self.assertRegex(text, r"permissions:\n      contents: write\n      id-token: write\n      attestations: write", k)

    def test_timeouts_come_from_the_variable_not_a_constant(self):
        for k in RELEASE_KINDS + ["outsider"]:
            for t in re.findall(r"timeout-minutes:\s*(.*)", (WORKFLOWS / f"{k}.yml").read_text()):
                self.assertNotRegex(t, r"^\d+$", k)

    def test_self_test_runs_every_new_reusable(self):
        text = (WORKFLOWS / "self-test.yml").read_text()
        for k in RELEASE_KINDS + ["outsider"]:
            self.assertIn(f"./.github/workflows/{k}.yml", text, k)
        self.assertIn("dry-run: true", text)
        needs = re.search(r"needs: \[lint.*\]", text).group(0)
        for j in ("rel-assert", "outsider-bare", "outsider-mac", "outsider-skip-assert"):
            self.assertIn(j, needs)

    def test_no_private_addresses_or_paths_in_new_files(self):
        files = [p for pat in (".github/workflows/release-*.yml", ".github/workflows/outsider.yml", ".github/actions/release-publish/*",
                               "bin/release-tool", "templates/*", "docs/*.md", "fixtures/release/**/*") for p in ROOT.glob(pat) if p.is_file()]
        self.assertTrue(files)
        for p in files:
            text = p.read_text(errors="replace")
            for bad in ("100.64.", "ts.net", "/home/", "/Users/"):
                self.assertNotIn(bad, text, f"{p.relative_to(ROOT)} has {bad}")

    def test_dotnet_release_does_not_force_assembly_name_on_referenced_projects(self):
        text = (ROOT / ".github/workflows/release-binary-dotnet.yml").read_text()
        self.assertNotIn("-p:AssemblyName", text, "a global AssemblyName renames every referenced project: NuGet 'Ambiguous project name'")
        self.assertIn("-getProperty:AssemblyName", text)

    def test_dotnet_releases_use_the_sdk_global_json_pins_when_no_version_is_given(self):
        # 2026-12-14: a Dependabot bump of global.json outran the runner image and implock's release died with "Install the [10.0.405] .NET SDK"
        for kind in ("release-nuget", "release-binary-dotnet"):
            text = (WORKFLOWS / f"{kind}.yml").read_text()
            self.assertIn("inputs.dotnet-version == '' && hashFiles('global.json') != ''", text, kind)
            self.assertIn("global-json-file: global.json", text, kind)

    def test_fixtures_exist_for_every_kind(self):
        for d in ("rust/Cargo.toml", "go/go.mod", "dotnet/fxbin.csproj", "nuget/fxlib.csproj", "python/pyproject.toml",
                  "files/one.txt", "outsider/ok.sh", "outsider/skip.sh"):
            self.assertTrue((ROOT / "fixtures/release" / d).is_file(), d)


class InstallScript(unittest.TestCase):
    TARGETS = ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "aarch64-apple-darwin"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.rel = self.t / "release"
        self.rel.mkdir()
        for target in self.TARGETS:
            stage = self.t / "stage"
            shutil.rmtree(stage, ignore_errors=True)
            stage.mkdir()
            (stage / "fxbin").write_text(f"#!/bin/sh\necho fxbin-for-{target}\n")
            os.chmod(stage / "fxbin", 0o755)
            name = f"fxbin-v1.2.3-{target}.tar.gz"
            subprocess.run(["tar", "-czf", str(self.rel / name), "-C", str(stage), "fxbin"], check=True)
            (self.rel / f"{name}.sha256").write_text(f"{sha256(self.rel / name)}  {name}\n")
        r = run(TOOL, "install", "--binary", "fxbin", "--repo", "owner/fx", "--tag", "v1.2.3",
                *[a for t in self.TARGETS for a in ("--target", t)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.script = self.rel / "install.sh"
        self.script.write_text(r.stdout)
        self.fake = self.t / "fakebin"
        self.fake.mkdir()
        self.dest = self.t / "dest"

    def uname(self, system, machine):
        p = self.fake / "uname"
        p.write_text(f'#!/bin/sh\ncase "$1" in -s) echo {system} ;; -m) echo {machine} ;; *) echo {system} ;; esac\n')
        p.chmod(p.stat().st_mode | stat.S_IEXEC)

    def install(self, **env):
        e = {"PATH": f"{self.fake}:{os.environ['PATH']}", "INSTALL_BASE_URL": f"file://{self.rel}", "INSTALL_DIR": str(self.dest),
             "HOME": str(self.t / "home"), **env}
        return subprocess.run(["sh", str(self.script)], capture_output=True, text=True, env=e)

    def test_installs_the_binary_for_this_platform(self):
        for system, machine, target in (("Linux", "x86_64", self.TARGETS[0]), ("Linux", "aarch64", self.TARGETS[1]),
                                        ("Darwin", "arm64", self.TARGETS[2])):
            shutil.rmtree(self.dest, ignore_errors=True)
            self.uname(system, machine)
            r = self.install()
            self.assertEqual(r.returncode, 0, r.stderr)
            out = subprocess.run([str(self.dest / "fxbin")], capture_output=True, text=True).stdout
            self.assertEqual(out.strip(), f"fxbin-for-{target}")

    def test_tampered_archive_is_refused_and_nothing_is_installed(self):
        self.uname("Linux", "x86_64")
        archive = self.rel / f"fxbin-v1.2.3-{self.TARGETS[0]}.tar.gz"
        archive.write_bytes(archive.read_bytes() + b"tampered")
        r = self.install()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("sha256 mismatch", r.stderr)
        self.assertFalse((self.dest / "fxbin").exists())
        self.assertEqual(list(self.dest.glob("*")) if self.dest.exists() else [], [])

    def test_wrong_checksum_file_is_refused(self):
        self.uname("Linux", "x86_64")
        sumfile = self.rel / f"fxbin-v1.2.3-{self.TARGETS[0]}.tar.gz.sha256"
        sumfile.write_text("0" * 64 + "  x\n")
        r = self.install()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.dest / "fxbin").exists())

    def test_unsupported_platform_is_refused(self):
        self.uname("Linux", "riscv64")
        r = self.install()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no build of fxbin", r.stderr)
        self.assertFalse(self.dest.exists())

    def test_version_pin_reaches_the_asset_name(self):
        self.uname("Linux", "x86_64")
        r = self.install(VERSION="v9.9.9")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("fxbin-v9.9.9-", r.stderr)
        r = self.install(VERSION="not-a-version")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("VERSION must look like", r.stderr)

    def test_script_is_shellcheck_clean(self):
        sc = shutil.which("shellcheck")
        if not sc:
            self.skipTest("shellcheck not installed")
        r = subprocess.run([sc, "-s", "sh", str(self.script)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_sums_cover_every_asset_but_not_themselves(self):
        r = run(TOOL, "sums", str(self.rel))
        self.assertEqual(r.returncode, 0, r.stderr)
        text = (self.rel / "SHA256SUMS").read_text()
        self.assertIn(f"{sha256(self.script)}  install.sh", text)
        self.assertNotIn("SHA256SUMS", text)
        self.assertNotIn(".sha256", text)


class ReleaseNotes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = self.tmp.name
        for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"],
                  ["config", "commit.gpgsign", "false"], ["config", "tag.gpgsign", "false"]):
            self.git(*c)
        self.n = 0

    def git(self, *a):
        r = subprocess.run(["git", *a], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def commit(self, subject, body=""):
        self.n += 1
        Path(self.repo, "f").write_text(str(self.n))
        self.git("add", "f")
        self.git("commit", "-q", "-m", subject + (f"\n\n{body}" if body else ""))

    def notes(self, tag, generated=""):
        g = Path(self.repo, ".gen")
        g.write_text(generated)
        r = run(TOOL, "notes", "--tag", tag, "--generated", str(g), cwd=self.repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_breaking_commits_produce_an_upgrading_section_first(self):
        self.commit("feat: first")
        self.git("tag", "v1.0.0")
        self.commit("feat!: drop the old flag")
        self.commit("fix: small thing", "BREAKING CHANGE: config key renamed to x")
        self.commit("chore: tidy")
        out = self.notes("v2.0.0", "## What's Changed\n* things")
        self.assertTrue(out.startswith("## Upgrading"), out)
        self.assertIn("since v1.0.0", out)
        self.assertIn("feat!: drop the old flag", out)
        self.assertIn("config key renamed to x", out)
        self.assertNotIn("chore: tidy", out)
        self.assertLess(out.index("## Upgrading"), out.index("## What's Changed"))

    def test_no_breaking_commit_means_no_upgrading_section(self):
        self.commit("feat: first")
        self.git("tag", "v1.0.0")
        self.commit("feat: more")
        out = self.notes("v1.1.0", "## What's Changed\n* more")
        self.assertNotIn("Upgrading", out)
        self.assertTrue(out.startswith("## What's Changed"))

    def test_breaking_commit_before_the_previous_tag_is_not_listed(self):
        self.commit("feat!: old break")
        self.git("tag", "v1.0.0")
        self.commit("fix: later")
        self.assertNotIn("Upgrading", self.notes("v1.0.1"))

    def test_stable_release_skips_prerelease_tags_when_looking_back(self):
        self.commit("feat: first")
        self.git("tag", "v1.0.0")
        self.commit("feat!: break in the rc")
        self.git("tag", "v2.0.0-rc.1")
        self.commit("fix: after rc")
        out = self.notes("v2.0.0")
        self.assertIn("since v1.0.0", out)
        self.assertIn("break in the rc", out)
        self.assertEqual(run(TOOL, "previous", "--tag", "v2.0.0-rc.2", cwd=self.repo).stdout.strip(), "v2.0.0-rc.1")

    def test_first_release_has_no_previous_tag(self):
        self.commit("feat!: initial design")
        out = self.notes("v0.1.0")
        self.assertTrue(out.startswith("## Upgrading"))
        self.assertNotIn(" since ", out)


class OutsiderRunner(unittest.TestCase):
    """The run step of outsider.yml, executed without a container against a stub curl that serves a local script."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.t = Path(self.tmp.name)
        (self.t / "bin").mkdir()
        stub = self.t / "bin/curl"
        stub.write_text('#!/bin/sh\nwhile [ $# -gt 0 ]; do case "$1" in -o) out=$2; shift ;; esac; shift; done\ncp "$SERVED" "$out"\n')
        stub.chmod(0o755)
        (self.t / "runner").mkdir()
        self.step = self.t / "step.sh"
        self.step.write_text(step_script("outsider", "run"))

    def run_script(self, body):
        served = self.t / "served.sh"
        served.write_text(body)
        out, summary = self.t / "out", self.t / "summary"
        out.write_text("")
        env = {"PATH": f"{self.t / 'bin'}:{os.environ['PATH']}", "SERVED": str(served), "GH_TOKEN": "tok", "SCRIPT": "s.sh",
               "REF": "abc", "CONTAINER": "", "GITHUB_API_URL": "https://api.example.com", "GITHUB_REPOSITORY": "o/r",
               "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary), "RUNNER_TEMP": str(self.t / "runner")}
        r = subprocess.run(["bash", str(self.step)], capture_output=True, text=True, env=env)
        return r, out.read_text()

    def test_clean_script_passes_and_is_not_skipped(self):
        r, out = self.run_script("echo hello\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("skipped=false", out)

    def test_nonzero_exit_fails_the_step(self):
        r, out = self.run_script("echo boom\nexit 3\n")
        self.assertEqual(r.returncode, 3)
        self.assertIn("skipped=false", out)

    def test_skip_line_sets_skipped_and_passes(self):
        r, out = self.run_script("echo 'OUTSIDER-SKIP: nothing to check'\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("skipped=true", out)
        self.assertIn("::notice", r.stdout)

    def test_a_skip_line_does_not_hide_a_failure(self):
        r, _ = self.run_script("echo 'OUTSIDER-SKIP: x'\nexit 1\n")
        self.assertEqual(r.returncode, 1)

    def test_script_sees_no_token_and_no_repo_files(self):
        r, _ = self.run_script('[ -z "${GH_TOKEN:-}" ] || exit 5\n[ -z "$(ls -A)" ] || exit 6\n')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
