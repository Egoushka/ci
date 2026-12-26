<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/readme/banner-dark.svg">
  <img alt="ci: Reusable GitHub Actions workflows for CI, releases and the README check, called by every repo of mine from one pinned tag." src=".github/readme/banner-light.svg" width="100%">
</picture>

<p>
  <a href="https://github.com/Egoushka/ci/actions/workflows/self-test.yml"><img alt="self-test" src="https://github.com/Egoushka/ci/actions/workflows/self-test.yml/badge.svg"></a>
  <a href="https://github.com/Egoushka/ci/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Egoushka/ci?label=release&color=9a5b00"></a>
  <a href="LICENSE"><img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-5f5a51"></a>
</p>

Reusable GitHub Actions workflows for CI, releases and the README check, called by every repo of mine from one pinned tag.

**Status: released.** The moving tag `v1` points at the newest release and moves on every `v1.x.y` release; a
breaking change would be a new major ([versions](docs/contract.md#versions)).

CI logic copied into many repos drifts, and a fix has to be made in each copy. Here each piece lives once and a repo
calls it: build and test per language, Dependabot auto-merge, tag-driven releases, and a check that a README follows
one structure and that its quickstart still works. `readme-kit`, the tool behind that last check, is in this repo too.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/readme/demo-dark.svg">
  <img alt="Terminal recording: readme-kit checks the fixture README and prints its quickstart" src=".github/readme/demo-light.svg">
</picture>

<sub>A real run of the kit built from this checkout, on <a href="fixtures/readme">fixtures/readme</a>, the README that
the <code>self-test</code> workflow checks on every pull request.</sub>

## Quickstart

You need git and a Rust toolchain. This builds `readme-kit` from a clone and runs its README check on the fixture that
this repo keeps for that purpose; it needs no account and no network access beyond the clone and the crates.

```sh
git clone --depth 1 https://github.com/Egoushka/ci && cd ci
cargo build --release --locked --quiet --manifest-path tools/readme-kit/Cargo.toml
tools/readme-kit/target/release/readme-kit check --repo fixtures/readme
```

The last line prints `README conforms (tool ci).` and the exit code is 0. A README that does not conform makes it exit
1 and print what to change.

### Call a stack from your repo

This needs a repository on GitHub, so it is not part of the proven quickstart. Pin to the major tag:

```yaml
name: ci
on: { pull_request: {}, workflow_dispatch: {} }
permissions: { contents: read }
jobs:
  ci:
    uses: Egoushka/ci/.github/workflows/node.yml@v1
    with: { node-version: "22", paths: "src/*\npackage*.json" }
```

Every input and output, the permissions a caller must grant and the variables a workflow reads are in
[docs/contract.md](docs/contract.md).

### Put a README under the check

```text
cargo build --release --manifest-path tools/readme-kit/Cargo.toml   # in a checkout of this repo
cd ../your-repo
readme-kit record      # runs the [[demo.step]] commands of .github/readme/readme.toml, then draws banner and demo
readme-kit check       # exits 1 and says what to change
```

Then add the caller workflow from [docs/readme.md](docs/readme.md), which runs `check` and, in a clean container, the
`## Quickstart` of your README on every change.

## What it does

- Stack workflows for `dotnet`, `node`, `go`, `python` and `rust`: build and test, path-aware, cancelled when
  superseded, cached.
- `dependabot-automerge`: merges patch and minor bumps once checks are green. Event-driven, no polling loop, and a
  human's pull request spends no runner.
- `agent-checks` and `image` (builds and pushes a container image) as callable workflows.
- `release-binary-rust`, `release-binary-go`, `release-binary-dotnet`, `release-nuget`, `release-python`,
  `release-files` and `release-notes`: tag-driven releases with checksums, a rendered `install.sh` and breaking-change
  notes. `outsider` runs a repo's own script the way a stranger would, in a clean container ([contract](docs/contract.md)).
- `readme`: runs `readme-kit check` and proves the quickstart of a README in a clean Docker container.
- `bin/ci-run`: the entrypoint that runs a stack's units; the stack workflows are thin shells over it, so the same
  units run on your machine: `bin/ci-run units go` prints the resolved units as JSON.
- `bin/ci-adopt`: rewrites a repo's workflows to call all of this. A dry run unless given `--write`.
- `readme-kit` (`record`, `render`, `check`, `snippet`, `quickstart`, `prove`): see [docs/readme.md](docs/readme.md).
- `bin/blood-sarif`: converts Blood's JSON diagnostics into SARIF 2.1.0 or GitHub Actions annotations for `blood check`, `lint` and `test`; see [docs/blood-sarif.md](docs/blood-sarif.md).

## What it does not do

- Deploy jobs and repo-specific steps stay in the repo that owns them.
- No workflow here runs by itself in your repo: you add a caller that names it.
- `readme-kit prove` needs Docker; `check` does not.
- The words of a README stay the author's: the kit draws the banner and the demo, and checks the order and the claims
  it can machine-check, nothing more.

## Pin a caller

| Pin | Moves | Use |
|---|---|---|
| `@v1` | on every `v1.x.y` release | default; what the repo contract renders |
| `@v1.2.3` | never (immutable tag) | a repo that must not change until it chooses |
| `@<40-char sha>` | never | the strictest; Dependabot (github-actions) proposes the bump |

Set `ci-ref` to the same ref as the `uses:` line when you pin to anything but `v1`: it picks the version of
`bin/ci-run` and `stacks/` the workflow runs.

## How it works

```mermaid
flowchart LR
  caller["repo workflow<br/>(rendered by ci-adopt)"] --> reusable["stack workflow<br/>node, go, dotnet, python, rust"]
  reusable --> run["bin/ci-run"]
  prover["the prover<br/>(check image)"] --> run
  run --> stacks["stacks/*.toml<br/>units and defaults"]
```

A stack workflow checks the repo out, fetches this repo at `ci-ref`, installs the toolchain with the setup action, then
calls `bin/ci-run run <stack>`. `ci-run` reads `stacks/<stack>.toml`: the setup commands and the units (`[[unit]]`
with `id`, `lang`, `run`, `covers`, `harness`, `pure`, the form the test cache uses). A caller input overrides a
`[vars]` entry, never a unit. The workflows add what only a runner needs: the runner choice (`runs-on` input, else the
repo variable `CI_RUNS_ON`, else GitHub-hosted), the cancel-in-progress group, the `paths` filter and the constants
guard.

The invariant: the units that run in the prover and in the fallback are the same file. `tests/` proves each
`stacks/*.toml` against the placeholders and the inputs each workflow passes. Every reusable is called from a fixture
project by `self-test` on each pull request.

Fast tier before a push: `python3 -m unittest discover -s tests`.

## Docs

- [docs/contract.md](docs/contract.md): every reusable, its inputs, outputs, permissions and the variables it reads.
- [docs/readme.md](docs/readme.md): the README system and how a repo adopts it.
- [UPGRADING.md](UPGRADING.md): what to change when a version changes something for callers.
- [CLAUDE.md](CLAUDE.md): rules and gotchas for working in this repo.

## Help and feedback

Found a bug or want something: [open an issue](https://github.com/Egoushka/ci/issues/new/choose). Questions and ideas
in the making: [Discussions](https://github.com/Egoushka/ci/discussions).

## Licence

MIT. See [LICENSE](LICENSE).
