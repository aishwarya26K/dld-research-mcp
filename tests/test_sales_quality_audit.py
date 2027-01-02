import csv
import tempfile
import unittest
from pathlib import Path

from scripts.audit_sales_quality import audit


FIELDS = [
    "source_row_number", "transaction_number", "instance_date", "area_name",
    "procedure_name", "transaction_value_aed", "actual_area_sqm",
    "property_subtype", "nearest_metro",
]


class SalesQualityAuditTests(unittest.TestCase):
    def _files(self, rows):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        source = root / "source.csv"
        source.write_text("source snapshot\n", encoding="utf-8")
        staging = root / "staging.csv"
        with staging.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return source, staging

    def test_flags_low_values_and_repeated_transaction_without_discarding_rows(self):
        base = dict(instance_date="2026-07-23 10:00:00", area_name="BUSINESS BAY",
                    procedure_name="Sale", transaction_value_aed="3000.00",
                    actual_area_sqm="70.00", property_subtype="Flat")
        source, staging = self._files([
            {**base, "source_row_number": 2, "transaction_number": "11-1-2026",
             "nearest_metro": "A"},
            {**base, "source_row_number": 3, "transaction_number": "11-1-2026",
             "nearest_metro": "B"},
        ])
        result = audit(source, staging)
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["unique_transaction_numbers"], 1)
        self.assertEqual(result["low_value_screening_aed"]["50000"]["records"], 2)
        self.assertEqual(result["duplicate_transaction_groups"][0]["varying_fields"],
                         ["nearest_metro"])

    def test_rejects_out_of_window_record(self):
        source, staging = self._files([dict(
            source_row_number=2, transaction_number="11-1-2026",
            instance_date="2026-06-16 10:00:00", area_name="BUSINESS BAY",
            procedure_name="Sale", transaction_value_aed="1000000",
            actual_area_sqm="70", property_subtype="Flat", nearest_metro="",
        )])
        with self.assertRaisesRegex(ValueError, "import contract"):
            audit(source, staging)

    def test_rejects_nonfinite_sale_value(self):
        source, staging = self._files([dict(
            source_row_number=2, transaction_number="11-1-2026",
            instance_date="2026-07-23 10:00:00", area_name="BUSINESS BAY",
            procedure_name="Sale", transaction_value_aed="NaN",
            actual_area_sqm="70", property_subtype="Flat", nearest_metro="",
        )])
        with self.assertRaisesRegex(ValueError, "import contract"):
            audit(source, staging)


if __name__ == "__main__":
    unittest.main()
