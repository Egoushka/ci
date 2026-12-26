# ci

The one place the CI of every repo of mine comes from. Public repo: no tailnet addresses, no secrets, no private repo names.
README says what it is; this file is what to know before changing it.

## Layout

- `.github/workflows/<stack>.yml` (dotnet, node, go, python, rust): thin shells. Checkout, toolchain setup, cache, then `bin/ci-run run <stack>`. GENERATED: edit `stacks/*.toml` for what runs, and the generator for the shell; do not hand-edit five copies. Until the generator lives in this repo, edit all five alike; `tests/test_ci.py` checks they agree with `stacks/`.
- `stacks/<stack>.toml`: units and defaults in the test-cache TOML form. `bin/ci-run`: the entrypoint the prover and the workflows both run. A caller input overrides a `[vars]` entry, never a unit.
- `dependabot-automerge`, `agent-checks`, `image`: other callable workflows. `self-test.yml` calls each of them; `release.yml` cuts a version of this repo (the floating `v1` moves with it). Consumer releases and their tags belong to `ws release` (workspace tool), not to a release-please workflow here. `release-*.yml` and `outsider.yml` are the release reusables (`bin/release-tool`, `templates/install.sh.in`, `.github/actions/release-publish`); the caller of a release workflow grants `contents`, `packages`, `id-token`, `attestations` write.
- `bin/ci-adopt`: rewrites a repo's workflows per the repo contract. Dry run unless `--write`. Not run across repos from here; the rollout does that.
- `.github/actions/constants-guard`: verbatim copy of the workspace `bin/ws-constants.py`.
- Shared checks, one copy each: `bin/price-guard` (one model price table), `bin/private-terms` (the `.private-terms` denylist), `bin/lockcheck` (unpinned installs). A repo copies `templates/ci-part` to `scripts/ci-part`, sets `ref` to a commit of this repo and calls `scripts/ci-part NAME`, locally and in CI. A change reaches a caller when its `ref` moves. Exit 4 means NOT RUN.

## Rules

- Fast tier before a push: `python3 -m unittest discover -s tests` and `actionlint .github/workflows/*.yml`. Devbox pushes skip pre-push.
- No fixed limits, timeouts or thresholds as constants (the constants guard fails the PR). A timeout, runner or cap is an input; the default comes from a repo variable (`CI_RUNS_ON`, `CI_TIMEOUT_MINUTES`) or GitHub's own ceiling, and the PR says why.
- Pin every third-party action to a full sha with the version in a comment.
- A merged change reaches callers only through the moving tag: ship, then run `release` with the next version.

## Gotchas

- A job-level `concurrency` group in a reusable must differ from the caller's group (`ci-${{ github.ref }}`), or the job cancels its own caller. Groups here start with `reusable-<name>-`.
- A called job cannot ask for more permissions than the caller grants: stack workflows stay at `contents: read`; the automerge caller must grant `contents`, `pull-requests` write and `checks`, `statuses` read.
- `uses:` takes no expression, so the `agent-checks` checker is pinned in its file, and a workflow cannot learn its own ref. That is why the stack and release workflows take `ci-ref` and check this repo out themselves; `@v1` callers get `ci-ref: v1`.
- `check_suite` does not fire for suites made by GitHub Actions, so automerge uses `pull_request` (arms native auto-merge behind a required check) and `workflow_run` (one look at every check, then merge).
- A merge made with `GITHUB_TOKEN` starts no push workflow. The optional secret `MERGE_TOKEN` is the way round.
- The nickel runner's disk is tmpfs: `/tmp` 2 GiB, `/work` 4 GiB, and `/home/runner` as large as the job's memory limit (`CI_MEM_BYTES`, homelab `stacks/ci-dispatch/src/spec.go`; it was a fixed 1 GiB until 2026-12-14, when the Android SDK install died there with "No space left on device"). Disk-full on the own runner is fixed by raising the tmpfs there, never by moving the job to a metered GitHub-hosted runner: the own runner is free.
- The nickel runner pool already points package managers at the ci-cache, so `cache: true` is harmless there and useful on GitHub-hosted runners.
- On the first release the workflows reference `@v1` of `constants-guard`, which resolves to the old tag until `release` moves it.

## Landing

Every change is a pull request: the GitHub ruleset on `main` requires one, so the repo has no `land = true` row in workspace `repos.toml`. `ws ship` opens the PR and merges it when its checks pass (`merge_policy = "green"`).

- The check is `python3 -m unittest discover -s tests`. `actionlint` is not on the box: the `lint` job of `self-test` runs it on `main`.
- Editing `stacks/*.toml` together with the generated stack workflows is one PR.
- After a merge the push fires `self-test` (every push), `readme` and `readme-check` (README and `.github/readme/` only). `image` is callable only; nothing releases by itself. A merged change reaches callers only through the moving tag: run `release` after.

