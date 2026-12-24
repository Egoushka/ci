#!/usr/bin/env python3
"""ws constants: the one registry of numbers (context/registry/constants.toml) and the guard that keeps bare numbers out.

  get NAME                   print an entry's value (OWNER/PHYSICAL) or its derivation (DERIVE)
  lint                       every entry has class, source, owner, why, wrong_when; OWNER has quote and value; DERIVE has derive and cold
  inventory [DIR] [--json]   every numeric constant in a tuning position and every starting-value marker under DIR (default: cwd)
  guard [--base REF] [DIR]   fail when the diff against REF (default origin/main) adds a bare number in a threshold/timeout/cap
                             position, or a snapshot number in instruction prose, with no `registry:<name>` or `derive:` on the
                             line or the line above. Exit 1 on a hit.
"""
import argparse, json, os, re, subprocess, sys, tomllib

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), ".."))
REGISTRY = os.path.join(ROOT, "context", "registry", "constants.toml")
CLASSES = {"DERIVE", "PHYSICAL", "OWNER"}
CODE = (".ts", ".tsx", ".js", ".mjs", ".cjs", ".py", ".go", ".cs", ".sh", ".rs", ".kt", ".dart")
PROSE_NAMES = ("CLAUDE.md", "AGENTS.md", "instructions.md", "traits.toml")
NAMES = r"(?:timeout|_ms|_msec|_secs?|_s|_sec|max|min|limit|cap|threshold|interval|ttl|share|pct|percent|retries|retry|budget|deadline|delay|backoff|burst|quota|window|after|every)"
# a name that carries a tuning word, assigned or passed a literal that is not 0/1/-1 (those are structure, not tuning)
ASSIGN = re.compile(rf"(?i)\b\w*{NAMES}\w*\s*(?:=|:|=>)\s*(-?\d[\d_]*(?:\.\d+)?)\b")
CALL = re.compile(r"(?i)\b(?:setTimeout|setInterval|sleep|timeout|Duration|FromSeconds|FromMilliseconds)\s*\(\s*(?:[^,()]+,\s*)?(\d[\d_]*(?:\.\d+)?)\b")
MARK = re.compile(r"STARTING[ ]VALUES?")
SNAP = re.compile(r"(?<![\w./-])(?:~?\d[\d,]*(?:\.\d+)?\s?(?:%|k\b|ms\b|min\b|hours?\b|days?\b|repos?\b|sessions?\b|PRs?\b|files?\b|tokens?\b|MB\b|GB\b|lines?\b|items?\b))")
REF = re.compile(r"registry:\s*\w+|derive:")
TRIVIAL = {"0", "1", "-1", "0.0", "1.0"}
_N = r"-?\d[\d_]*(?:\.\d+)?"
# derive: the deadline of one external call, set where the call is made, passed as a keyword or an option (`run(cmd, timeout=N)`,
# `{ timeout: N }`, `AbortSignal.timeout(N)`, `sock.settimeout(N)`, a lowercase `timeout=N,` line of its own). It is not a design threshold.
# A named constant (`TIMEOUT_MS = N`), retries, sleeps and intervals still need a registry or derive reference.
IO_TIMEOUT = re.compile(rf"(?<=[(,{{])(\s*)[a-z_]*timeout\w*\s*[=:]\s*{_N}\b(?=\s*[,)}}])|\b(?:AbortSignal\.timeout|settimeout|setdefaulttimeout)\s*\(\s*{_N}\s*\)|^(\s*)[a-z_]*timeout\w*\s*[=:]\s*{_N}\s*[,)]\s*$")


def load():
    with open(REGISTRY, "rb") as f:
        return tomllib.load(f)


def lint(reg):
    errs = []
    for name, e in (reg.get("entry") or {}).items():
        for k in ("class", "source", "owner", "why", "wrong_when"):
            if not e.get(k):
                errs.append(f"{name}: missing {k}")
        c = e.get("class")
        if c not in CLASSES:
            errs.append(f"{name}: class must be one of {sorted(CLASSES)}")
        if c == "OWNER" and not (e.get("quote") and "value" in e):
            errs.append(f"{name}: OWNER needs his quoted words and a value")
        if c == "DERIVE" and not (e.get("derive") and e.get("cold")):
            errs.append(f"{name}: DERIVE needs derive and cold")
        if c == "DERIVE" and "value" in e:
            errs.append(f"{name}: DERIVE carries no value, it is computed")
    if not (reg.get("cold_start") or {}).get("rule"):
        errs.append("cold_start.rule missing: the cold-start rule is stated once, there")
    return errs


def hits_in(path, line):
    """Reasons this line is a bare number, empty when it is fine."""
    out = []
    if path.endswith(CODE):
        line = IO_TIMEOUT.sub(" ", line)
        for rx in (ASSIGN, CALL):
            for m in rx.finditer(line):
                if m.group(1) not in TRIVIAL:
                    out.append(f"bare number {m.group(1)} in a tuning position")
        if MARK.search(line):
            out.append("starting-value marker: reference a registry entry or derive it")
    if os.path.basename(path) in PROSE_NAMES or path.startswith(("context/global/", "docs/specs/")) and path.endswith(".md"):
        if SNAP.search(line) or MARK.search(line):
            out.append("snapshot number in prose: use the live command that prints it, or a registry entry")
    return out


def is_test(path):
    b = os.path.basename(path)
    return "/test" in "/" + path or b.startswith(("test_", "test-")) or ".test." in b or ".spec." in b or "fixtures" in path or "vendor" in path or "node_modules" in path


def scan_lines(path, lines):
    found, prev = [], ""
    for n, line in lines:
        if not (REF.search(line) or REF.search(prev)):
            for why in hits_in(path, line):
                found.append((path, n, why, line.strip()[:140]))
        prev = line
    return found


def cmd_guard(a):
    d = os.path.realpath(a.dir)
    # -C: a module moved out of a hyphen launcher's path is a copy of code the guard already saw, not new lines
    diff = subprocess.run(["git", "-C", d, "diff", "-U1", "-C", "--no-color", f"{a.base}...HEAD"], capture_output=True, text=True)
    if diff.returncode:
        sys.exit(f"guard: git diff failed: {diff.stderr.strip()}")
    found, path, n, buf = [], None, 0, []
    def restored(p):
        """True when the branch puts the file back, byte for byte, to a version the base branch already held: a revert adds
        no new number, and a file the host compares byte for byte (homelab-sync.sh) cannot take a marker comment."""
        blob = subprocess.run(["git", "-C", d, "rev-parse", "-q", "--verify", f"HEAD:{p}"], capture_output=True, text=True).stdout.strip()
        if not blob:
            return False
        log = subprocess.run(["git", "-C", d, "log", "--format=", "--raw", "--no-abbrev", "--no-renames", a.base, "--", p], capture_output=True, text=True).stdout
        return any(len(f := ln.split()) > 3 and blob in (f[2], f[3]) for ln in log.splitlines() if ln.startswith(":"))
    def flush():
        if path and not is_test(path):
            hits = scan_lines(path, buf)
            if hits and not restored(path):
                found.extend(hits)
    for raw in diff.stdout.splitlines():
        if raw.startswith("+++ "):
            flush(); buf = []
            path = raw[6:] if raw.startswith("+++ b/") else None
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw); n = int(m.group(1)) - 1 if m else 0
        elif raw.startswith("+") and not raw.startswith("+++"):
            n += 1; buf.append((n, raw[1:]))
        elif raw.startswith(" "):
            n += 1; buf.append((n, raw[1:]))   # context line, kept so a `registry:` comment above an added line counts
    flush()
    added = [h for h in found]
    for p, ln, why, text in added:
        print(f"{p}:{ln}: {why}\n    {text}")
    if added:
        print(f"\nguard: {len(added)} hit(s). Reference `registry:<name>` (context/registry/constants.toml) or `derive:<from what>` on the line or the one above.")
        return 1
    print("guard: clean")
    return 0


def cmd_inventory(a):
    d = os.path.realpath(a.dir)
    files = subprocess.run(["git", "-C", d, "ls-files"], capture_output=True, text=True).stdout.splitlines()
    rows = []
    for rel in files:
        if is_test(rel) or not (rel.endswith(CODE) or rel.endswith(".md") or os.path.basename(rel) in PROSE_NAMES):
            continue
        try:
            with open(os.path.join(d, rel), errors="replace") as f:
                lines = list(enumerate(f.read().splitlines(), 1))
        except OSError:
            continue
        rows += scan_lines(rel, lines)
    if a.json:
        print(json.dumps([dict(file=p, line=n, why=w, text=t) for p, n, w, t in rows], indent=1))
    else:
        by = {}
        for p, *_ in rows:
            by[p] = by.get(p, 0) + 1
        for p, c in sorted(by.items(), key=lambda kv: -kv[1]):
            print(f"{c:4} {p}")
        print(f"total {len(rows)} in {len(by)} files (source: git ls-files in {d}, now)")
    return 0


def cmd_get(a):
    e = (load().get("entry") or {}).get(a.name)
    if not e:
        sys.exit(f"ws constants: no entry {a.name}")
    print(e["derive"] if e["class"] == "DERIVE" else e["value"])
    return 0


def main(argv):
    p = argparse.ArgumentParser(prog="ws constants", description=__doc__.split("\n")[0])
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("lint")
    g = s.add_parser("get"); g.add_argument("name")
    i = s.add_parser("inventory"); i.add_argument("dir", nargs="?", default="."); i.add_argument("--json", action="store_true")
    q = s.add_parser("guard"); q.add_argument("dir", nargs="?", default="."); q.add_argument("--base", default="origin/main")
    a = p.parse_args(argv)
    if a.cmd == "lint":
        errs = lint(load())
        print("\n".join(errs) or "registry: ok")
        return 1 if errs else 0
    return {"get": cmd_get, "inventory": cmd_inventory, "guard": cmd_guard}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
