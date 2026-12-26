"""The shared checks catch a planted fault, and templates/ci-part runs them at its pinned commit or says NOT RUN."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROW = 'PRICES = {\n    "sonnet": {"input": 3, "output": 15},\n}\n'
# Without the caller's GIT_* (a git hook sets them), so every command here acts on its own temp repo.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def run(*argv, cwd=None, **env):
    return subprocess.run([str(a) for a in argv], cwd=cwd, env={**ENV, **env}, capture_output=True, text=True)


class Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def repo(self, name, files):
        d = self.tmp / name
        d.mkdir()
        run("git", "init", "-q", d)
        for path, text in files.items():
            (d / path).parent.mkdir(parents=True, exist_ok=True)
            (d / path).write_text(text)
        run("git", "add", "-A", cwd=d)
        return d


class PriceGuard(Temp):
    def guard(self, d):
        return run(ROOT / "bin/price-guard", d)

    def test_planted_row_fails_and_clean_tree_passes(self):
        bad = self.guard(self.repo("bad", {"prices.py": ROW}))
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertIn("prices.py:2", bad.stdout)
        ok = self.guard(self.repo("ok", {"a.py": "x = 1\n", "docs/p.md": ROW, "prices/models.json": ROW}))
        self.assertEqual(ok.returncode, 0, ok.stdout)

    def test_long_file_with_no_blank_line_is_scanned_once(self):
        ledger = "".join(json.dumps({"model": "sonnet", "item": i, "note": "baseline:sonnet"}) + "\n" for i in range(1500))
        d = self.repo("big", {"ledger.jsonl": ledger, "table.py": ROW})
        out = subprocess.run([str(ROOT / "bin/price-guard"), str(d)], env=ENV, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 1)
        self.assertNotIn("ledger.jsonl", out.stdout)


class PrivateTerms(Temp):
    def check(self, d, arg="--cached"):
        return run(ROOT / "bin/private-terms", arg, cwd=d)

    def test_planted_term_in_index_and_message_fails(self):
        d = self.repo("r", {"a.txt": "talk to Zebulon\n", ".gitignore": ".private-terms\n"})
        (d / ".private-terms").write_text("# names\nzebulon\n")
        self.assertEqual(self.check(d).returncode, 1)
        msg = self.tmp / "msg"
        msg.write_text("fix: ask zebulon\n")
        self.assertEqual(self.check(d, msg).returncode, 1)
        msg.write_text("fix: a typo\n")
        self.assertEqual(self.check(d, msg).returncode, 0)

    def test_missing_list_and_broken_pattern_are_not_a_pass(self):
        d = self.repo("r", {"a.txt": "x\n"})
        self.assertEqual(self.check(d).returncode, 1)
        (d / ".private-terms").write_text("(\n")
        self.assertEqual(self.check(d).returncode, 1)

    def test_list_forms(self):
        d = self.repo("r", {"a.txt": "talk to Zebulon\n", ".gitignore": ".private-terms\n"})
        terms = d / ".private-terms"
        for text in ("", "# only a comment\n\n", "\r\n"):
            terms.write_text(text)
            self.assertEqual(self.check(d).returncode, 1, repr(text))
        terms.write_text("zebulon\n")
        terms.chmod(0)
        if not os.access(terms, os.R_OK):
            self.assertEqual(self.check(d).returncode, 1)

    def test_list_saved_elsewhere(self):
        d = self.repo("r", {"a.txt": "talk to Zebulon\n", ".gitignore": ".private-terms\n"})
        msg = self.tmp / "msg"
        msg.write_text("fix: ask zebulon\n")
        for data in (b"# names\r\nzebulon\r\n", b"\xef\xbb\xbfzebulon\n"):
            (d / ".private-terms").write_bytes(data)
            self.assertEqual(self.check(d).returncode, 1, data)
            self.assertEqual(self.check(d, msg).returncode, 1, data)

    def test_own_sign_off_and_the_verbose_diff_are_not_the_message(self):
        d = self.repo("r", {"a.txt": "x\n"})
        (d / ".private-terms").write_text("zebulon\nprivate\n")
        msg = self.tmp / "msg"
        msg.write_text("fix: x\n\nSigned-off-by: t <t@t>\n# ------------------------ >8 ------------------------\n-zebulon\n")
        run("git", "config", "user.name", "t", cwd=d)
        (d / ".private-terms").write_text("zebulon\nt@t\n")
        out = self.check(d, msg)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_linked_worktree_uses_the_main_list_and_its_own_wins(self):
        d = self.repo("r", {"a.txt": "x\n", ".gitignore": ".private-terms\n"})
        (d / ".private-terms").write_text("zebulon\n")
        run("git", "commit", "-qm", "init", cwd=d)
        linked = self.tmp / "linked"
        run("git", "worktree", "add", "-q", "--detach", linked, cwd=d)
        (linked / "b.txt").write_text("zebulon\n")
        run("git", "add", "b.txt", cwd=linked)
        out = self.check(linked)
        self.assertEqual(out.returncode, 1)
        self.assertIn("b.txt:1:", out.stderr)
        (linked / ".private-terms").write_text("someone-else\n")
        self.assertEqual(self.check(linked).returncode, 0)


class CiPart(Temp):
    """The stub a repo copies, run against a local stand-in for this repo."""

    def setUp(self):
        super().setUp()
        self.source = self.repo("source", {})
        (self.source / "bin").mkdir()
        (self.source / "bin/price-guard").write_bytes((ROOT / "bin/price-guard").read_bytes())
        (self.source / "bin/price-guard").chmod(0o755)
        run("git", "add", "-A", cwd=self.source)
        run("git", "commit", "-qm", "kit", cwd=self.source)
        ref = run("git", "rev-parse", "HEAD", cwd=self.source).stdout.strip()
        self.stub = self.tmp / "ci-part"
        self.stub.write_text((ROOT / "templates/ci-part").read_text().replace("ref=CI_PART_REF", f"ref={ref}"))
        self.stub.chmod(0o755)
        self.env = {"XDG_CACHE_HOME": str(self.tmp / "cache"), "CI_KIT_URL": f"file://{self.source}"}

    def test_fetches_once_and_the_planted_row_fails(self):
        bad = self.repo("bad", {"prices.py": ROW})
        first = run(self.stub, "price-guard", bad, **self.env)
        self.assertEqual(first.returncode, 1, first.stderr)
        cached = run(self.stub, "price-guard", bad, **{**self.env, "CI_KIT_URL": "file:///nowhere"})
        self.assertEqual(cached.returncode, 1, cached.stderr)

    def test_git_settings_from_the_environment_reach_the_fetch(self):
        bad = self.repo("bad", {"prices.py": ROW})
        env = {
            **self.env,
            "CI_KIT_URL": "kit:source",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.file://{self.source}.insteadOf",
            "GIT_CONFIG_VALUE_0": "kit:source",
        }
        out = run(self.stub, "price-guard", bad, **env)
        self.assertEqual(out.returncode, 1, out.stderr)

    def test_in_a_git_hook_the_callers_repo_is_left_alone(self):
        bad = self.repo("bad", {"prices.py": ROW})
        before = run("git", "count-objects", cwd=bad).stdout
        out = run(self.stub, "price-guard", bad, cwd=bad, GIT_DIR=str(bad / ".git"), GIT_INDEX_FILE=str(bad / ".git/index"), **self.env)
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertEqual(run("git", "count-objects", cwd=bad).stdout, before)

    def test_path_prints_the_script(self):
        out = run(self.stub, "--path", "price-guard", **self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(Path(out.stdout.strip()).is_file())

    def test_pin_forms(self):
        template = (ROOT / "templates/ci-part").read_text()
        run("git", "branch", "pin", cwd=self.source)
        for ref in ("pin", "v1.3.0", "abc1234", "CI_PART_REF"):
            self.stub.write_text(template.replace("ref=CI_PART_REF", f"ref={ref}"))
            out = run(self.stub, "price-guard", ".", **self.env)
            self.assertEqual(out.returncode, 4, ref)
            self.assertIn("NOT RUN", out.stderr)

    def test_unreachable_or_missing_part_is_not_run_never_a_pass(self):
        gone = run(self.stub, "price-guard", ".", **{**self.env, "CI_KIT_URL": "file:///nowhere"})
        self.assertEqual(gone.returncode, 4)
        self.assertIn("NOT RUN", gone.stderr)
        missing = run(self.stub, "no-such-check", **self.env)
        self.assertEqual(missing.returncode, 4)
        self.assertIn("NOT RUN", missing.stderr)


if __name__ == "__main__":
    unittest.main()
