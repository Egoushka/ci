# Contract

What a caller can rely on. Every workflow is `on: workflow_call`. A reusable workflow's secrets are named per workflow; none is required except where stated.

## Shared inputs and variables

| Name | Where | Meaning |
|---|---|---|
| `runs-on` | input, all | JSON for `runs-on`, for example `["self-hosted","linux"]`. Empty: variable `CI_RUNS_ON`, else `["ubuntu-latest"]`. |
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

Caller grants `contents: write`, `pull-requests: write`, `checks: read`, `statuses: read` and listens to `workflow_run` (completed) of every workflow that runs on pull requests, with `branches: ['dependabot/**']` so a human's pull request starts nothing. A repo whose workflows never run on pull requests has no automerge workflow: nothing would ever run for it to merge on. The `pull_request` trigger (opened, synchronize, reopened) is only for a base branch with a required status check, where it arms native auto-merge; without one it answers `waiting` and costs a run per push. Inputs: `merge-method` (squash), `update-types` (`patch,minor`), `allow-zero-minor` (false). Optional secret `MERGE_TOKEN`. Output `decision`: ignored, held, armed, waiting, failed, no-checks, merged. The job is skipped for any actor that is not Dependabot, so a human's pull request spends no runner. Never merges when no check ran.

## agent-checks

Pull requests only. Inputs: `base` (`auto`: the merge commit's first parent), `skip-owner-prs` (false).

## image

Builds and pushes a container image through your own BuildKit: the calling repo sets the variables `CI_BUILDKIT_ADDR` and `CI_IMAGE_RUNS_ON`. See the header of `.github/workflows/image.yml` for its inputs. Callers are pinned by sha.

## Release workflows and outsider

`release-binary-rust`, `release-binary-go`, `release-binary-dotnet`, `release-nuget`, `release-python`, `release-files` and `release-notes` cut a GitHub release from a pushed `v*.*.*` tag (or `workflow_dispatch` on that tag, with `tag`). The caller passes `secrets: inherit` and grants `contents`, `packages`, `id-token` and `attestations` write (a called job cannot ask for more than the caller grants). Every one takes `tag` (empty: the pushed tag; `vX.Y.Z` or `vX.Y.Z-suffix`, a suffix makes a prerelease), `dry-run` (build, render and upload workflow artifacts `release-assets-<kind>`, create no release), `ci-ref` (ref of this repo that supplies the publish action; `v1` by default, pin it like the `uses:` line) and `timeout-minutes` (0: the `CI_TIMEOUT_MINUTES` variable). Outputs: `tag`, `release-url`. A named tag is read as `refs/tags/<tag>`. Each release starts with a `source` job: it stops the run when the tag is missing, when a branch has the tag's name, and when the run is not on the tag's commit: start a manual release on the tag (`gh workflow run release.yml --ref vX.Y.Z -f tag=vX.Y.Z`). A dry run checks the same and stops the same, with one difference: before the tag exists it builds the commit it is on and warns that a release needs the tag. Every other job takes the commit it resolved, and the tag is read again before an attestation or a publish step.

| Workflow | Inputs | Assets |
|---|---|---|
| `release-binary-rust` | `binary`, `package`, `features`, `targets` (JSON of target and runner; default linux x86_64, linux arm64, macOS arm64), `working-directory` | `<binary>-<tag>-<target>.tar.gz` and `.sha256` per target, `SHA256SUMS`, `install.sh` |
| `release-binary-go` | `binary`, `package`, `version-var` (ldflags -X target), `working-directory` | same |
| `release-binary-dotnet` | `binary`, `project`, `runtimes` (JSON of rids), `dotnet-version` (empty: the SDK `global.json` pins) | same, self-contained single file |
| `release-nuget` | `projects`, `nuget-user` (trusted publishing), `dotnet-version` (empty: the SDK `global.json` pins); optional secret `NUGET_API_KEY` | `.nupkg`, `SHA256SUMS`; pushed to nuget.org only with the key or `nuget-user` |
| `release-python` | `python-version`, `pypi` (publish with trusted publishing), `working-directory` | sdist and wheel, `SHA256SUMS` |
| `release-files` | `name`, `include` (newline-separated globs), `working-directory` | `<name>-<tag>.tar.gz`, `SHA256SUMS` |
| `release-notes` | none | notes only |

`install.sh` is rendered per release (`curl -fsSL .../releases/latest/download/install.sh | sh`): it picks the archive by `uname`, verifies the sha256 and refuses on a mismatch, and honours `VERSION`, `INSTALL_DIR` and `INSTALL_BASE_URL`. Release notes are GitHub's generated notes; commits marked `!` or with a `BREAKING CHANGE:` footer since the previous stable tag open the notes with an `Upgrading` section. Binaries of public repos get a build-provenance attestation.

`outsider` runs a repo's own script the way a stranger would: no checkout, empty environment, non-root user, in a container. Inputs: `script` (`.github/outsider.sh`), `timeout-minutes` (0: `CI_TIMEOUT_MINUTES`), `runs-on` (`ubuntu-24.04`, or a JSON array), `container` (`ubuntu:24.04`; empty string runs on the runner itself, for `macos-latest`). Output `skipped`: true when the script printed a line starting `OUTSIDER-SKIP:`. A non-zero exit fails the job; whether a skip is acceptable is the caller's call. Diagnostics: `docs/diagnostics.md`.

## Versions

`vX.Y.Z` tags are immutable and each has a GitHub release; `vX` moves to the latest release of that major. A breaking change (an input removed or its meaning changed, a permission added) is a new major.
