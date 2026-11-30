#!/usr/bin/env python3
"""Audit a CSV file for common data quality problems using only Python's stdlib."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

DATE_HINT = re.compile(r"date|time|created|updated|timestamp", re.I)
ID_HINT = re.compile(r"(^id$|_id$|^id_|identifier|email)", re.I)


def parse_number(value: str) -> float | None:
    """Parse a plain number, returning None for blanks and non-numeric text."""
    try:
        number = float(value.strip())
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def quartiles(values: list[float]) -> tuple[float, float]:
    ordered = sorted(values)
    if len(ordered) < 4:
        return ordered[0], ordered[-1]
    middle = len(ordered) // 2
    lower = ordered[:middle]
    upper = ordered[middle:] if len(ordered) % 2 == 0 else ordered[middle + 1 :]
    return statistics.median(lower), statistics.median(upper)


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]], list[str]]:
    """Read UTF-8 CSV and report structural issues without guessing at a schema."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError("The file is empty or has no header row.")
        headers = [str(header or "").strip() for header in reader.fieldnames]
        issues: list[str] = []
        if any(not header for header in headers):
            issues.append("One or more column headers are blank.")
        duplicates = [name for name, count in Counter(headers).items() if count > 1 and name]
        if duplicates:
            issues.append("Duplicate column headers: " + ", ".join(duplicates))
        rows: list[dict[str, str]] = []
        for row_number, row in enumerate(reader, start=2):
            if None in row:
                issues.append(f"Row {row_number} has more values than the header.")
            normalized = {key: (value or "").strip() for key, value in row.items() if key is not None}
            if not any(normalized.values()):
                issues.append(f"Row {row_number} is completely blank.")
            rows.append(normalized)
        return headers, rows, issues


def audit(path: Path) -> dict[str, Any]:
    headers, rows, structural_issues = read_csv(path)
    row_count = len(rows)
    column_results: list[dict[str, Any]] = []
    for name in headers:
        values = [row.get(name, "") for row in rows]
        nonblank = [value for value in values if value]
        missing = row_count - len(nonblank)
        result: dict[str, Any] = {
            "name": name or "(blank header)",
            "missing_count": missing,
            "missing_percent": round(missing / row_count * 100, 1) if row_count else 0.0,
            "unique_count": len(set(nonblank)),
            "duplicate_key_candidate": bool(name and ID_HINT.search(name)),
        }
        if name and DATE_HINT.search(name):
            invalid = [value for value in nonblank if not _is_date(value)]
            result["inferred_type"] = "date"
            result["invalid_count"] = len(invalid)
            result["invalid_examples"] = invalid[:3]
        else:
            numeric = [parse_number(value) for value in nonblank]
            valid_numbers = [value for value in numeric if value is not None]
            if nonblank and len(valid_numbers) / len(nonblank) >= 0.8:
                result["inferred_type"] = "numeric"
                result["numeric_count"] = len(valid_numbers)
                result["invalid_count"] = len(nonblank) - len(valid_numbers)
                if valid_numbers:
                    result["min"] = round(min(valid_numbers), 4)
                    result["max"] = round(max(valid_numbers), 4)
                    result["mean"] = round(statistics.mean(valid_numbers), 4)
                    q1, q3 = quartiles(valid_numbers)
                    spread = q3 - q1
                    outliers = [v for v in valid_numbers if v < q1 - 1.5 * spread or v > q3 + 1.5 * spread]
                    result["iqr_outlier_count"] = len(outliers)
                    result["iqr_outlier_examples"] = [round(v, 4) for v in outliers[:5]]
            else:
                result["inferred_type"] = "text"
        column_results.append(result)

    serialized = [tuple(row.get(header, "") for header in headers) for row in rows]
    duplicate_rows = sum(count - 1 for _, count in Counter(serialized).items() if count > 1)
    nonblank_rows = sum(any(row.values()) for row in rows)
    score = _score(row_count, len(headers), column_results, duplicate_rows, structural_issues)
    findings = _findings(column_results, duplicate_rows, structural_issues)
    return {
        "file": path.name,
        "row_count": row_count,
        "column_count": len(headers),
        "nonblank_row_count": nonblank_rows,
        "duplicate_row_count": duplicate_rows,
        "quality_score": score,
        "quality_label": _label(score),
        "findings": findings,
        "structural_issues": structural_issues,
        "columns": column_results,
    }


def _is_date(value: str) -> bool:
    try:
        date.fromisoformat(value[:10])
        return True
    except ValueError:
        return False


def _score(row_count: int, column_count: int, columns: list[dict[str, Any]], duplicate_count: int, issues: list[str]) -> int:
    if not row_count or not column_count:
        return 0
    total_cells = row_count * column_count
    missing = sum(column["missing_count"] for column in columns)
    invalid = sum(column.get("invalid_count", 0) for column in columns)
    penalties = (missing / total_cells) * 45 + (invalid / max(1, total_cells - missing)) * 35
    penalties += min(20, duplicate_count / row_count * 20)
    penalties += min(20, len(issues) * 4)
    return max(0, round(100 - penalties))


def _label(score: int) -> str:
    if score >= 95:
        return "Excellent"
    if score >= 80:
        return "Good"
    if score >= 60:
        return "Needs review"
    return "Poor"


def _findings(columns: list[dict[str, Any]], duplicates: int, structural: list[str]) -> list[str]:
    findings = list(structural)
    if duplicates:
        findings.append(f"{duplicates} duplicate row(s) detected.")
    for column in columns:
        name = column["name"]
        if column["missing_count"]:
            findings.append(f"{name}: {column['missing_count']} missing value(s) ({column['missing_percent']}%).")
        if column.get("invalid_count"):
            findings.append(f"{name}: {column['invalid_count']} value(s) do not match the inferred {column['inferred_type']} type.")
        if column.get("iqr_outlier_count"):
            findings.append(f"{name}: {column['iqr_outlier_count']} numeric outlier(s) by the 1.5×IQR rule; review in context.")
    return findings


def render_text(report: dict[str, Any]) -> str:
    lines = [
        f"CSV quality audit — {report['file']}",
        "=" * (21 + len(report["file"])),
        f"Rows: {report['row_count']}  |  Columns: {report['column_count']}  |  Duplicate rows: {report['duplicate_row_count']}",
        f"Quality score: {report['quality_score']}/100 ({report['quality_label']})",
        "",
        "Column profile:",
    ]
    for column in report["columns"]:
        detail = f"{column['inferred_type']}; {column['unique_count']} unique; {column['missing_count']} missing"
        if "min" in column:
            detail += f"; range {column['min']} to {column['max']}"
        if column.get("invalid_count"):
            detail += f"; {column['invalid_count']} invalid"
        if column.get("iqr_outlier_count"):
            detail += f"; {column['iqr_outlier_count']} possible outlier(s)"
        lines.append(f"  • {column['name']}: {detail}")
    lines += ["", "Findings:"]
    lines.extend(f"  • {finding}" for finding in report["findings"])
    if not report["findings"]:
        lines.append("  No common quality issues detected.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Profile and audit a CSV file for common data quality issues.")
    parser.add_argument("csv_file", type=Path, help="Path to a UTF-8 CSV file")
    parser.add_argument("--json", dest="json_path", type=Path, help="Write a machine-readable report to this path")
    parser.add_argument("--fail-on-findings", action="store_true", help="Exit with status 1 when findings are detected")
    args = parser.parse_args(argv)
    if not args.csv_file.is_file():
        parser.error(f"CSV file not found: {args.csv_file}")
    try:
        report = audit(args.csv_file)
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        print(f"Could not audit CSV: {error}", file=sys.stderr)
        return 2
    print(render_text(report))
    if args.json_path:
        args.json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nJSON report saved to {args.json_path}")
    return int(bool(args.fail_on_findings and report["findings"]))


if __name__ == "__main__":
    raise SystemExit(main())

