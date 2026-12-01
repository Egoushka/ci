# ci

Reusable GitHub Actions workflows for the repos of Egoushka: `dotnet`, `node`, `go`, `python`, `rust`
(`.github/workflows/<stack>.yml`, `on: workflow_call`).

A repo does not copy them. Its `stack` in the workspace manifest (`repos.toml`) selects one, and `ws repos apply`
renders a thin caller (`.github/workflows/ci.yml`). A pull request from the owner is gated by the `fast-tier` status;
these jobs run on fork and bot PRs, on `workflow_dispatch` (the merge train) and on the nightly run.

Each stack workflow also runs `.github/actions/constants-guard` on a pull request: it fails when the diff adds a bare number in a
threshold, timeout or cap position unless `registry:<name>` or `derive:<from what>` is on the line or the one above
(`ws constants guard` in the workspace; the script here is a verbatim copy of `bin/ws-constants.py`).

Call one by hand:

```yaml
jobs:
  ci:
    uses: Egoushka/ci/.github/workflows/node.yml@v1
    with: { node-version: "22" }
```

Check: `gh workflow list -R <repo>` shows `ci`; the caller's run starts the `<stack>` job of this repo.

MIT, see `LICENSE`.
