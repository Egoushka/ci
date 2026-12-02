# Contract

What a caller can rely on. Every workflow is `on: workflow_call`. A reusable workflow's secrets are named per workflow; none is required except where stated.

## Shared inputs and variables

| Name | Where | Meaning |
|---|---|---|
| `runs-on` | input, all | JSON for `runs-on`, for example `["self-hosted","nickel"]`. Empty: variable `CI_RUNS_ON`, else `["ubuntu-latest"]`. |
| `timeout-minutes` | input, all | `0` (default) takes variable `CI_TIMEOUT_MINUTES`, else 360, GitHub's ceiling for a job. No timeout of ours. |
| `CI_RUNS_ON`, `CI_TIMEOUT_MINUTES` | repo variables | Read from the calling repo. |

## Stack workflows: dotnet, node, go, python, rust

Permissions needed: `contents: read`. Skipped on a pull request from the owner unless `run-on-owner-prs` (the `fast-tier` status gates those); runs on fork and bot pull requests, push, `workflow_dispatch` and schedule. Concurrency: cancels a superseded pull request run.

Common inputs: `working-directory` (".", project directory), `paths` (newline-separated globs; with a pull request and no changed file matching, the job passes without running and `ran` is `false`), `cache` (true), `constants-guard` (true), `run-on-owner-prs` (false), `ci-ref` (`v1`: ref of this repo that supplies `bin/ci-run` and `stacks/`).

Output: `ran` (`true`, `false` when `paths` matched nothing, empty when skipped).

| Workflow | Own inputs (default) | Units (`stacks/<stack>.toml`) |
|---|---|---|
| `node` | `node-version` (24), `install-command` (`npm ci`), `test-command` (`npm test --if-present`), `build-command` (`npm run build --if-present`) | node/test, node/build |
| `go` | `go-version-file` (`go.mod`), `test-args` | go/vet, go/test |
| `python` | `python-version` (3.13), `install-command`, `test-command` (`python -m pytest`) | python/test |
| `rust` | `cargo-args` | rust/build, rust/test (`--locked`) |
| `dotnet` | `dotnet-version` (global.json), `solution`, `configuration` (Release), `warnaserror` (true), `test-args` | dotnet/build, dotnet/test; restore is setup |

## dependabot-automerge

Caller grants `contents: write`, `pull-requests: write`, `checks: read`, `statuses: read` and listens to `pull_request` (opened, synchronize, reopened) and `workflow_run` (completed) of every workflow that runs on pull requests. Inputs: `merge-method` (squash), `update-types` (`patch,minor`), `allow-zero-minor` (false). Optional secret `MERGE_TOKEN`. Output `decision`: ignored, held, armed, waiting, failed, no-checks, merged. The job is skipped for any actor that is not Dependabot, so a human's pull request spends no runner. Never merges when no check ran.

## agent-checks

Pull requests only. Inputs: `base` (`auto`: the merge commit's first parent), `skip-owner-prs` (false).

## release-please

Needs the variable `RELEASE_APP_ID` (or input `app-id`) and the secret `RELEASE_APP_PRIVATE_KEY`; it fails at once naming what is missing. Inputs: `config-file`, `manifest-file`, `release-type`, `dry-run` (no release, no pull request, no App token). Outputs: `release-created`, `tag-name`.

## image

Builds and pushes a container image on the runner pool; see the header of `.github/workflows/image.yml` for its inputs. Callers are pinned by sha.

## Versions

`vX.Y.Z` tags are immutable and each has a GitHub release; `vX` moves to the latest release of that major. A breaking change (an input removed or its meaning changed, a permission added) is a new major.
