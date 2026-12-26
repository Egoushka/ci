#!/usr/bin/env python3
"""Tests for bin/lockcheck. Offline: every repo is a temp dir."""
import json, os, subprocess, sys, tempfile, unittest
from importlib.util import module_from_spec, spec_from_loader
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.realpath(__file__))
_loader = SourceFileLoader("ci_lockcheck", os.path.join(HERE, "..", "bin", "lockcheck"))
ci_lockcheck = module_from_spec(spec_from_loader(_loader.name, _loader))
_loader.exec_module(ci_lockcheck)


def repo(files):
    d = tempfile.mkdtemp()
    for rel, text in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    return d


def wf(*runs, extra=""):
    steps = "".join(f"      - run: {r}\n" for r in runs)
    return {".github/workflows/ci.yml": f"name: ci\non: push\njobs:\n  j:\n    runs-on: ubuntu-24.04\n    steps:\n{extra}{steps}"}


def found(files, scripts=()):
    return [w for _, _, w in ci_lockcheck.scan(repo(files), scripts)]


class Workflow(unittest.TestCase):
    def test_unpinned_installs_fail(self):
        for cmd in ["pip install lxml", "uv pip install requests", "python3 -m pip install --upgrade pip",
                    "uv run --with duckdb python x.py", "npm install -g typescript", "npm i -g @scope/tool",
                    "npx cowsay hi", "go install example.com/x/cmd@latest",
                    "curl -fsSL https://example.com/install.sh | sh",
                    "curl -fsSL https://example.com/releases/latest/install.sh | bash"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(len(found(wf(cmd))), 1, cmd)

    def test_pinned_installs_pass(self):
        for cmd in ["pip install lxml==6.1.0 uv==0.13.7", "uv pip install requests==2.0.0", "uv run --with duckdb==2.0.0 python x.py",
                    "npm install -g typescript@5.4.5", "npm i -g @scope/tool@1.2.3", "npx cowsay@1.6.0 hi", "npm ci", "uv sync --frozen",
                    "go install example.com/x/cmd@v1.2.3", "pip install .", "pip install ./dist/x.whl",
                    "curl -fsSL https://example.com/v1.2.3/install.sh | sh",
                    "curl -fsSL https://x.dev/install.sh | VERSION=1.4.0 sh"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(found(wf(cmd)), [], cmd)

    def test_line_number_and_format(self):
        d = repo(wf("echo hi", "pip install lxml"))
        out = subprocess.run([sys.executable, os.path.join(HERE, "..", "bin", "lockcheck"), "--dir", d], capture_output=True, text=True)
        self.assertEqual(out.returncode, 1)
        self.assertEqual(out.stdout.strip(), ".github/workflows/ci.yml:8 `lxml` has no == pin")

    def test_continuation_lines(self):
        files = {".github/workflows/ci.yml": "jobs:\n  j:\n    steps:\n      - run: |\n          pip install \\\n            lxml\n"}
        self.assertEqual(len(found(files)), 1)

    def test_actions_by_branch(self):
        files = wf(extra="      - uses: actions/checkout@main\n      - uses: a/b@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n      - uses: ./local\n")
        self.assertEqual(found(files), ["action `actions/checkout@main` follows a branch"])

    def test_requirements_file(self):
        self.assertEqual(found({**wf("pip install -r req.txt"), "req.txt": "lxml==6.1.0\n"}), [])
        self.assertEqual(found({**wf("pip install -r req.txt"), "req.txt": "lxml\n"}), ["`-r req.txt` holds a requirement with no == pin or hash"])
        self.assertEqual(found({**wf("pip install -r req.txt"), "req.txt": "lxml>=1 \\\n  --hash=sha256:ab\n"}), [])

    def test_npx_lockfile_backed(self):
        pj = json.dumps({"devDependencies": {"typescript": "5.4.5"}})
        lock = json.dumps({"packages": {"node_modules/typescript": {"bin": {"tsc": "bin/tsc"}}}})
        files = {**wf("npx tsc --noEmit", "npx playwright test"), "package.json": pj, "package-lock.json": lock}
        self.assertEqual(found(files), ["npx `playwright` has no version and is not in a package.json"])

    def test_a_link_out_of_the_repo_and_a_repo_inside_it_are_not_searched(self):
        d = repo({**wf("npx left", "npx linked", "npx nested"), "app/package.json": '{"dependencies": {"left": "1"}}',
                  "sub/.git": "gitdir: x", "sub/package.json": '{"dependencies": {"nested": "1"}}'})
        os.symlink(repo({"package.json": '{"dependencies": {"linked": "1"}}'}), os.path.join(d, "scratch"))
        self.assertEqual([w for _, _, w in ci_lockcheck.scan(d)],
                         [f"npx `{x}` has no version and is not in a package.json" for x in ("linked", "nested")])


class Scripts(unittest.TestCase):
    def test_called_script_is_followed(self):
        files = {**wf("bash tools/setup.sh"), "tools/setup.sh": "set -e\nnpm install -g typescript\n", "tools/other.sh": "npm install -g left\n"}
        d = repo(files)
        self.assertEqual([(f, w) for f, _, w in ci_lockcheck.scan(d)], [("tools/setup.sh", "npm install `typescript` has no @version")])

    def test_script_called_by_script(self):
        files = {**wf("bash a.sh"), "a.sh": "bash b.sh\n", "b.sh": "pip install x\n"}
        self.assertEqual(len(found(files)), 1)

    def test_pep723_bounds(self):
        py = '# /// script\n# dependencies = [\n#   "markitdown",\n#   "lxml<6.2",\n#   "pyyaml==6.0.4",\n# ]\n# ///\nprint(1)\n'
        self.assertEqual(found({**wf("python3 tool.py"), "tool.py": py}), ["PEP 723 dependency `markitdown` has no ==, ~= or < bound"])

    def test_ws_test_sweeps_bin(self):
        files = {**wf("bin/ws test"), "bin/x.py": 'import subprocess\nsubprocess.run(["uv", "run", "--with", "duckdb", "python3", "y.py"])\n',
                 "bin/test_x.py": 'run("pip install fixture")\n'}
        self.assertEqual(found(files), ["`--with duckdb` has no == pin"])

    def test_code_prose_is_not_read(self):
        files = {**wf("python3 x.py"), "x.py": '"""Run `uv run --with duckdb` yourself."""\nprint("needs pip install x")\n'}
        self.assertEqual(found(files), [])

    def test_clean_exit_zero(self):
        d = repo(wf("npm ci"))
        self.assertEqual(ci_lockcheck.main(["--dir", d]), 0)

    def test_this_repo_is_clean(self):
        self.assertEqual(ci_lockcheck.scan(os.path.dirname(HERE)), [])


if __name__ == "__main__":
    unittest.main()
