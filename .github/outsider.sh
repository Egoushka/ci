#!/usr/bin/env bash
# Clean-install check for a repo that ships reusable workflows: there is nothing to install, so a stranger's first run
# is calling one. This acts as that stranger (fresh HOME, empty working directory, bare PATH, nothing from this
# checkout): from the published tag `v1` only, it reads the README, takes every workflow it tells a caller to use,
# fetches that file at v1 and checks that it exists, is a callable workflow, parses, and has every input the README's
# example passes. No published release is a failure, not a skip.
# Optional: GH_TOKEN raises the GitHub API rate limit; it is never required.
set -euo pipefail

repo=Egoushka/ci
tag=v1

fail() { echo "OUTSIDER-FAIL: $*" >&2; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export HOME="$work/home"
mkdir -p "$HOME" "$work/cwd"
cd "$work/cwd"
export PATH=/usr/local/bin:/usr/bin:/bin
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME
command -v curl >/dev/null || fail "curl is required on the machine"

auth=()
[ -z "${GH_TOKEN:-}" ] || auth=(-H "Authorization: Bearer $GH_TOKEN")

echo "== latest release of $repo"
code=$(curl -sS -o "$work/latest.json" -w '%{http_code}' ${auth[@]+"${auth[@]}"} \
  -H 'Accept: application/vnd.github+json' "https://api.github.com/repos/$repo/releases/latest") \
  || fail "could not reach the GitHub API"
case "$code" in
  200) ;;
  404) fail "$repo has no published release yet; there is nothing to call" ;;
  403 | 429) fail "GitHub API rate limit (HTTP $code); set GH_TOKEN and retry" ;;
  *) fail "GitHub API answered HTTP $code" ;;
esac
latest=$(sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' "$work/latest.json" | head -n 1)
[ -n "$latest" ] || fail "the latest release has no tag_name"
echo "latest: $latest"
case "$latest" in
  "$tag".*) ;;
  *) fail "the latest release $latest is not on the major tag $tag the README tells callers to pin" ;;
esac

raw() { curl -fsSL "https://raw.githubusercontent.com/$repo/$tag/$1" -o "$2" || fail "$1 is not published at $tag"; }

echo "== the README at $tag"
raw README.md "$work/README.md"
# every `uses: Egoushka/ci/.github/workflows/<file>@<ref>` line of the README names a workflow a caller may use
grep -oE "uses: $repo/\.github/workflows/[a-z0-9-]+\.yml@" "$work/README.md" | sort -u > "$work/uses" || true
[ -s "$work/uses" ] || fail "the README at $tag shows no workflow to call"

yaml_parse=no
if command -v python3 >/dev/null && python3 -c 'import yaml' 2>/dev/null; then yaml_parse=yes; fi

while read -r _ ref; do
  path=${ref#"$repo"/}
  path=${path%@}
  name=${path##*/}
  echo "== $path"
  raw "$path" "$work/$name"
  grep -qE '^on:' "$work/$name" || fail "$path has no top-level on:"
  grep -qE '^  workflow_call:' "$work/$name" || fail "$path is not callable: no workflow_call trigger"
  grep -qE '^jobs:' "$work/$name" || fail "$path has no jobs"
  if [ "$yaml_parse" = yes ]; then
    python3 -I -c 'import sys, yaml; yaml.safe_load(open(sys.argv[1]))' "$work/$name" || fail "$path does not parse as YAML"
  fi

  # the keys of the README example that calls this workflow: from its uses line to the end of its code block
  awk -v want="$ref" '
    index($0, want) { on = 1; next }
    on && /^```/ { exit }
    on { print }' "$work/README.md" |
    sed -E 's/"[^"]*"//g' | grep -oE '[a-z][a-z0-9-]*:' | tr -d ':' | grep -vx with | sort -u > "$work/keys" || true
  while read -r key; do
    grep -qE "^      $key:" "$work/$name" || fail "the README passes input '$key' that $path does not declare"
    echo "input $key: declared"
  done < "$work/keys"
done < "$work/uses"

echo "== parse check: $([ "$yaml_parse" = yes ] && echo 'YAML parser' || echo 'structure only (no python3 with PyYAML on this machine)')"
echo "outsider: OK"
