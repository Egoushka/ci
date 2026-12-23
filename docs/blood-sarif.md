# blood-sarif

`bin/blood-sarif` converts the JSON that `blood check`, `blood lint` and `blood test` write with
`--format=json` into SARIF 2.1.0 (the format GitHub code scanning, editors and CI dashboards read) or
into GitHub Actions workflow annotations. It uses only the Python standard library.

Blood currently emits check diagnostics as formatted strings and test failures as free-form details, so
the converter parses those fields and keeps each finding's rule id, severity, message and file/line/column.
It does not invent locations it cannot find.

## Usage

Run Blood from the repository root so its relative paths match the SARIF artifact URIs:

```text
blood check --format=json > blood.sarif.json
python3 bin/blood-sarif blood.sarif.json --output blood.sarif

blood lint --format=json | python3 bin/blood-sarif --format github
```

Options:

| Option | Effect |
|---|---|
| `<input>` | Blood JSON file; omit it or pass `-` to read stdin. |
| `--format sarif\|github` | Output format; `sarif` is the default. |
| `--output FILE`, `-o FILE` | Write to a file instead of stdout. |
| `--root DIR` | Resolve absolute source paths relative to this directory (useful when Blood ran in a package subdirectory). |

Input shapes understood:

- `blood check --format=json`: `diagnostics` strings of the form
  `[stage] rejected code: message at file:line:col`, with the `--> file:line:col` line as fallback.
- `blood lint --format=json`: structured `diagnostics` (or `findings`) with `span`, `severity`, `message`,
  `fix` and `notes`, plus `dead.dead` definitions when `--dead` is on. Dead definitions become
  `dead_code` results.
- `blood test --format=json`: failed or refused `choices`, taking the file and line from the detail's
  `(file:line)` when present, and the test name and failure detail as the message.
- Error envelopes such as `{"ok": false, "error": "no_project", "message": "..."}` become one error
  result named after the error.

The converter exits 0 after writing output, including when there are findings; exit 2 means the input
could not be read or parsed. Keep Blood's own exit code to fail the step.

## GitHub Actions

For annotations in the job log, no extra permissions are needed:

```yaml
- name: Lint
  run: |
    set +e
    blood lint --format=json > blood.json
    code=$?
    python3 bin/blood-sarif --format github blood.json
    exit $code
```

For code scanning alerts, upload the SARIF result (requires `security-events: write` and code scanning
enabled on the repository):

```yaml
permissions:
  contents: read
  security-events: write
steps:
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
  - name: Check
    run: |
      set +e
      blood check --format=json > blood.json
      code=$?
      python3 bin/blood-sarif blood.json --output blood.sarif
      exit $code
  - if: always()
    uses: github/codeql-action/upload-sarif@107d1bed955603d0450c957e04541fd3660ec063 # v3.39.7
    with:
      sarif_file: blood.sarif
```

`blood` is installed by Blood's own setup action; this tool only converts its output.
