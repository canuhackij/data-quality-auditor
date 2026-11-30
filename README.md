# CSV Data Quality Auditor

A small, dependency-free command-line tool that helps analysts inspect a CSV before using it in a report, model, or workflow. It profiles columns, flags common quality issues, produces a readable summary, and can save a JSON report for automation.

## What it checks

- Empty headers, repeated column names, blank rows, and row-width mismatches
- Missing values and duplicate rows
- Lightweight type inference for numeric columns and date-like column names
- Numeric ranges, means, and potential outliers using the 1.5×IQR rule
- A transparent 0–100 quality score to prioritize review

The score is a triage aid, not a certification. Type inference uses conservative heuristics, date fields should use ISO `YYYY-MM-DD` values, and outliers need domain context before removal.

## Requirements

Python 3.10 or newer. No third-party packages are needed.

## Quick start

```bash
python audit_csv.py sample_data/orders.csv
python audit_csv.py sample_data/orders.csv --json report.json
python audit_csv.py sample_data/orders.csv --fail-on-findings
```

Exit codes: `0` means the audit ran (or no findings when `--fail-on-findings` is set), `1` means findings were detected with that flag, and `2` means the input could not be audited.

## Example output

```text
CSV quality audit — orders.csv
Rows: 15  |  Columns: 9  |  Duplicate rows: 0
Quality score: 99/100 (Excellent)
Column profile:
  • order_id: text; 15 unique; 0 missing
  • order_date: date; 15 unique; 0 missing; 1 invalid
```

The sample file is synthetic and intentionally includes a missing field and an invalid date so findings are visible. It contains no real customer information.

## Run tests

```bash
python -m unittest -v
```

## Project structure

```text
audit_csv.py               CSV reader, profiling, scoring, and CLI
test_audit_csv.py          Standard-library unit tests
sample_data/orders.csv     Synthetic sample dataset
```

## Limitations

The tool does not modify source data, validate business-specific rules, infer currency semantics, or treat statistical outliers as errors. Review the report and apply domain knowledge before taking action.

## License

MIT.

