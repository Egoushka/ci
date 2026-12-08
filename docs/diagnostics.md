# Diagnostics

Every installer and release check fails with one line that says what is wrong and what to do. This page lists them.

## install.sh

| Message | Meaning | Fix |
|---|---|---|
| `install: sha256 mismatch for <archive> ... refusing to install` | The downloaded archive does not match its `.sha256` file. Nothing was installed. | Retry; if it persists the release or a mirror is damaged: open an issue on the repo. |
| `install: no build of <binary> for <os> on <arch>` | The release has no archive for this platform. | Build from source, or ask for the target. |
| `install: could not fetch <url>` | Network failure or the tag has no such asset. | Check `VERSION` and the connection. |
| `install: VERSION must look like v1.2.3` | `VERSION` is not a release tag. | Pass a tag such as `v1.2.3`. |
| `note: <dir> is not on your PATH` | Installed fine; the directory is not searched. | Add it to `PATH` or set `INSTALL_DIR`. |

## Release workflows

| Message | Meaning | Fix |
|---|---|---|
| `tag must look like v1.2.3` | The tag is not `vX.Y.Z` or `vX.Y.Z-suffix`. | Push a valid tag. |
| `no archive <binary>-<tag>-*.tar.gz` | A build job produced nothing for the `binary` input. | The `binary` input must equal the built binary name. |
| `Not pushing to nuget.org` (notice) | No `NUGET_API_KEY` secret and no `nuget-user`. | Pass one if the package should go to nuget.org; the packages are still on the release. |
| `could not generate release notes` (warning) | GitHub could not generate notes; the release has only the Upgrading section. | None needed. |

## outsider

| Message | Meaning | Fix |
|---|---|---|
| `outsider skipped: OUTSIDER-SKIP: <reason>` (notice) | The script chose to skip, for example because nothing is published yet. | The caller's contract check decides whether that is acceptable. |
| exit code of the script | The job fails with the script's own exit code; its output is in the step summary. | Run the script in a clean container: `docker run --rm -it ubuntu:24.04`. |
