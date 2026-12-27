# The README system

One structure for the README of every public repo, under a picture of its own, produced by `tools/readme-kit` and checked by the
`readme` reusable workflow. The words stay the author's; the banner, the demo and the order are the system's.

## What a README carries, in order

1. **Banner**: `.github/readme/banner-{light,dark}.svg` in a `<picture>`, drawn from `.github/readme/readme.toml`: the name,
   the tags, and on the right the first lines of the real demo, fading out. Paper and graphite with one amber edge,
   the accent of hrabovskyi.online.
   A repo with a **welcome picture** sets `welcome = "what the picture shows"` instead: `.github/readme/welcome.svg` (880
   wide) and `welcome-phone.svg` (480 wide, shown up to 600 px). It is drawn by hand from what that one program does, so a
   newcomer gets the point before reading. No two repos share a form, a cast or a lettering.
2. **Badges** (optional, one line): each one links to what it measures (CI run, package page, licence).
3. **The promise**: one line, verbatim from `promise` in readme.toml. It is also the alt text of the banner and the
   repo description.
4. **Demo** (tools and libraries): a terminal card drawn from a recording (`[[demo.step]]`, run by
   `readme-kit record`), from a kept transcript of a real run (`demo.transcript`), or a screenshot of the running
   product (`demo.image`). Never a mock.
5. `## Quickstart` (tools and libraries): shell blocks a stranger pastes. CI runs them in a clean container and
   fails unless the script exits 0 having reached its last line. Other kinds owe none, and `prove` passes them.
6. `## What it does`, then `## What it does not do` (tools and libraries).
7. `## Help and feedback`: links the repo's issues or discussions.

Other sections go anywhere between. No emoji in headings, no selling words (the list is in `check.rs`).

## Adopt it in a repo

```sh
cargo build --release --manifest-path tools/readme-kit/Cargo.toml   # in a checkout of this repo
KIT=$PWD/tools/readme-kit/target/release/readme-kit
cd ../your-repo
$EDITOR .github/readme/readme.toml        # name, promise, kind, tags, [demo], [quickstart] image
$KIT record                        # or: $KIT render, when the demo is a transcript or an image
$KIT snippet banner; $KIT snippet demo   # paste into README.md
$KIT check && $KIT prove           # prove needs Docker
```

Then add `.github/workflows/readme.yml`:

```yaml
name: readme
on:
  pull_request:
    paths: [README.md, ".github/readme/readme.toml", ".github/readme/**", ".github/workflows/readme.yml"]
  push:
    branches: [main]
  schedule:
    - cron: "17 5 * * 1"   # weekly: the quickstart still works against what is on main
  workflow_dispatch:
permissions:
  contents: read
jobs:
  readme:
    uses: Egoushka/ci/.github/workflows/readme.yml@v1
    with:
      ci-ref: v1
```

## readme.toml

It lives at `.github/readme/readme.toml`, not `.github/readme.toml`: GitHub takes any `.github/readme.*` file as the README, and on a profile repo it showed the toml instead of README.md. The kit still reads the old path.

```toml
name = "chargehand"                  # as on GitHub
promise = "One line: what you get."  # the first paragraph, verbatim
kind = "tool"                        # tool | library | list | site | profile | lab; tool and library owe demo + quickstart
tags = ["C# / .NET 10", "MCP server"]
specimen = ["lines for the banner", "when there is no demo"]
welcome = "A lock opens for one key."  # the repo has its own picture; replaces the banner, this is its alt text

[demo]
title = "what the recording shows"
cols = 84                            # wrap width of the terminal card
transcript = "docs/demo.md"          # a kept real run, quoted as is
show = "46-58"                       # its lines to quote

[[demo.step]]                        # or: commands readme-kit record runs and records
cmd = "mytool --help"
show = "1-12"                        # output lines to keep; the rest folds to "…"

[quickstart]
image = "mcr.microsoft.com/dotnet/sdk:10.0"   # the clean container; needs bash, and git when the quickstart clones
```

`readme-kit check` also fails when a generated SVG differs from what readme.toml and the recording produce, so the
pictures are never edited by hand. `social.svg` is the 1280x640 social preview card; GitHub takes it as a PNG upload
in the repo settings.
