import csv
import tempfile
import unittest
from pathlib import Path

from audit_csv import audit, quartiles, render_text


class AuditCsvTests(unittest.TestCase):
    def audit_text(self, content):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "sample.csv"
        path.write_text(content, encoding="utf-8")
        return audit(path)

    def test_profiles_columns_and_missing_values(self):
        report = self.audit_text("order_id,order_date,amount\n1,2025-01-01,12\n2,2025-01-02,\n")
        self.assertEqual(report["row_count"], 2)
        self.assertEqual(report["quality_score"], 92)
        amount = next(column for column in report["columns"] if column["name"] == "amount")
        self.assertEqual(amount["missing_count"], 1)
        self.assertEqual(amount["inferred_type"], "numeric")
        self.assertIn("Good", render_text(report))

    def test_duplicate_rows_and_invalid_dates_are_reported(self):
        report = self.audit_text("id,created_at\n1,2025-01-01\n1,2025-01-01\n2,not-a-date\n")
        self.assertEqual(report["duplicate_row_count"], 1)
        created = next(column for column in report["columns"] if column["name"] == "created_at")
        self.assertEqual(created["invalid_count"], 1)
        self.assertTrue(any("duplicate row" in item for item in report["findings"]))

    def test_structural_rows_are_detected(self):
        report = self.audit_text("a,b\n1,2,3\n,\n")
        self.assertEqual(len(report["structural_issues"]), 2)
        self.assertTrue(any("blank" in item.lower() for item in report["findings"]))

    def test_iqr_quartiles(self):
        self.assertEqual(quartiles([1, 2, 3, 4, 5, 6, 100]), (2, 6))

    def test_duplicate_headers_are_detected(self):
        report = self.audit_text("value,value\n1,2\n")
        self.assertTrue(any("Duplicate column headers" in issue for issue in report["structural_issues"]))


if __name__ == "__main__":
    unittest.main()

