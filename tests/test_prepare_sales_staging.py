import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import prepare_sales_staging


class PrepareSalesStagingTests(unittest.TestCase):
    def test_rejects_nonfinite_value_without_replacing_existing_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.csv"
            output = root / "staging.csv"
            output.write_text("previous valid staging\n", encoding="utf-8")
            headers = [name for name in prepare_sales_staging.SOURCE_COLUMNS if name]
            with source.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["GROUP_EN", *headers])
                writer.writeheader()
                row = dict.fromkeys(writer.fieldnames, "")
                row.update(GROUP_EN="Sales", INSTANCE_DATE="2026-07-23 10:00:00",
                           TRANSACTION_NUMBER="11-1-2026", AREA_EN="BUSINESS BAY",
                           TRANS_VALUE="NaN")
                writer.writerow(row)
            with patch.object(prepare_sales_staging, "SOURCE", source), \
                 patch.object(prepare_sales_staging, "OUTPUT", output):
                with self.assertRaisesRegex(ValueError, "Invalid sale value"):
                    prepare_sales_staging.main()
            self.assertEqual(output.read_text(encoding="utf-8"), "previous valid staging\n")
            self.assertEqual(list(root.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
