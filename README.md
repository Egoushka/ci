<!-- readme:header:start -->
<p>
  <img alt="status: Active" src="https://img.shields.io/badge/status-Active-2ea44f">
  <img alt="last commit" src="https://img.shields.io/github/last-commit/Egoushka/ci?label=last%20change">
</p>
<!-- readme:header:end -->

# ci

> Reusable GitHub Actions workflows and one runner-agnostic test entrypoint, so every repo of mine gets its CI from one place.

<!-- readme:status:start -->
**Active**. I work on it this month.
<!-- readme:status:end -->

```mermaid
flowchart LR
  caller["repo workflow<br/>(rendered by ci-adopt)"] --> reusable["stack workflow<br/>node, go, dotnet, python, rust"]
  reusable --> run["bin/ci-run"]
  prover["the prover<br/>(check image)"] --> run
  run --> stacks["stacks/*.toml<br/>units and defaults"]
```

## Why

CI logic copied into many repos drifts, and a fix has to be made in each copy. Here each piece lives once and a repo calls it.

- Stack workflows for `dotnet`, `node`, `go`, `python` and `rust`: build and test, path-aware, cancelled when superseded, cached.
- `dependabot-automerge`: merges patch and minor bumps once checks are green. Event-driven, no polling loop, and a human's pull request spends no runner.
- `agent-checks`, `release-please` and `image` (builds and pushes a container image) as callable workflows.
- `release-binary-*`, `release-nuget`, `release-python`, `release-files`, `release-notes` and `outsider`: tag-driven releases with checksums, a rendered `install.sh` and breaking-change notes, and a stranger's-eye check of a repo's install path ([contract](docs/contract.md)).
- `bin/ci-run`: the entrypoint that runs a stack's units. The prover (the checker that replaces CI) runs it in the check image; the stack workflows are thin shells over the same call and serve as the fallback when the prover is down.
- `bin/ci-adopt`: rewrites a repo's workflows to call all of this.

Not here: deploy jobs and repo-specific steps; those stay in the repo that owns them.

## Quick start

Call a stack from a repo, pinned to the major tag:

```yaml
name: ci
on: { pull_request: {}, workflow_dispatch: {} }
permissions: { contents: read }
jobs:
  ci:
    uses: Egoushka/ci/.github/workflows/node.yml@v1
    with: { node-version: "22", paths: "src/*\npackage*.json" }
```

Run the same units on your machine, or see what a stack runs:

```sh
bin/ci-run units go                      # the resolved units, as JSON
bin/ci-run run node --dir path/to/repo   # setup, then each unit; the first failure stops it
bin/ci-adopt path/to/repo                # dry run: the diff of the workflows it would write
python3 -m unittest discover -s tests    # this repo's fast tier
```

## Pin a caller

| Pin | Moves | Use |
|---|---|---|
| `@v1` | on every `v1.x.y` release | default; what the repo contract renders |
| `@v1.2.3` | never (immutable tag) | a repo that must not change until it chooses |
| `@<40-char sha>` | never | the strictest; Dependabot (github-actions) proposes the bump |

Set `ci-ref` to the same ref as the `uses:` line when you pin to anything but `v1`: it picks the version of `bin/ci-run` and `stacks/` the workflow runs.

## How it works

A stack workflow checks the repo out, fetches this repo at `ci-ref`, installs the toolchain with the setup action, then calls `bin/ci-run run <stack>`. `ci-run` reads `stacks/<stack>.toml`: the setup commands and the units (`[[unit]]` with `id`, `lang`, `run`, `covers`, `harness`, `pure`, the form the test cache uses). A caller input overrides a `[vars]` entry, never a unit. The workflows add what only a runner needs: the runner choice (`runs-on` input, else the repo variable `CI_RUNS_ON`, else GitHub-hosted), the cancel-in-progress group, the `paths` filter and the constants guard.

The invariant: the units that run in the prover and in the fallback are the same file. `tests/` proves each `stacks/*.toml` against the placeholders and the inputs each workflow passes.

Every reusable is called from a fixture project by `self-test` on each pull request.

## Docs

- `docs/contract.md`: every reusable, its inputs, outputs, permissions and the variables it reads.
- `CLAUDE.md`: rules and gotchas for working in this repo.

<!-- readme:footer:start -->
---

<sub>Made by [Yehor Hrabovskyi](https://hrabovskyi.online) · [MIT licence](LICENSE).</sub>
<!-- readme:footer:end -->

MIT, see `LICENSE`.
