"""Produce a validated PostgreSQL staging CSV from the DLD export."""

import csv
import hashlib
import os
import tempfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "transactions-2026-12-17.csv"
OUTPUT = ROOT / "sales_staging_2026-06-17_2026-12-17.csv"
START, END = date(2026, 6, 17), date(2026, 12, 17)
COLUMNS = [
    "source_row_number", "transaction_number", "instance_date", "procedure_name",
    "offplan_status", "freehold_status", "usage_name", "area_name",
    "property_type", "property_subtype", "transaction_value_aed",
    "procedure_area_sqm", "actual_area_sqm", "rooms", "parking",
    "nearest_metro", "nearest_mall", "nearest_landmark", "total_buyers",
    "total_sellers", "master_project", "project_name",
]
SOURCE_COLUMNS = [
    None, "TRANSACTION_NUMBER", "INSTANCE_DATE", "PROCEDURE_EN",
    "IS_OFFPLAN_EN", "IS_FREE_HOLD_EN", "USAGE_EN", "AREA_EN",
    "PROP_TYPE_EN", "PROP_SB_TYPE_EN", "TRANS_VALUE", "PROCEDURE_AREA",
    "ACTUAL_AREA", "ROOMS_EN", "PARKING", "NEAREST_METRO_EN",
    "NEAREST_MALL_EN", "NEAREST_LANDMARK_EN", "TOTAL_BUYER",
    "TOTAL_SELLER", "MASTER_PROJECT_EN", "PROJECT_EN",
]


def main():
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    count = 0
    temporary_path = None
    try:
        with SOURCE.open(encoding="utf-8-sig", newline="") as src, tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", dir=OUTPUT.parent,
            prefix=f".{OUTPUT.name}.", suffix=".tmp", delete=False,
        ) as dst:
            temporary_path = Path(dst.name)
            reader = csv.DictReader(src)
            expected = {name for name in SOURCE_COLUMNS if name} | {"GROUP_EN"}
            if not expected.issubset(reader.fieldnames or []):
                raise ValueError("DLD export columns do not match expected schema")
            writer = csv.DictWriter(dst, fieldnames=COLUMNS)
            writer.writeheader()
            for source_row_number, row in enumerate(reader, start=2):
                when = datetime.fromisoformat(row["INSTANCE_DATE"]).date()
                if not START <= when <= END:
                    continue
                if row["GROUP_EN"] != "Sales":
                    raise ValueError(f"Non-sale row in selected window: {source_row_number}")
                if not row["TRANSACTION_NUMBER"] or not row["AREA_EN"]:
                    raise ValueError(f"Missing required field at row {source_row_number}")
                try:
                    value = Decimal(row["TRANS_VALUE"])
                except (InvalidOperation, TypeError) as exc:
                    raise ValueError(f"Invalid sale value at row {source_row_number}") from exc
                if not value.is_finite() or value <= 0:
                    raise ValueError(f"Invalid sale value at row {source_row_number}")
                writer.writerow({
                    column: source_row_number if source_column is None else row[source_column]
                    for column, source_column in zip(COLUMNS, SOURCE_COLUMNS)
                })
                count += 1
        os.replace(temporary_path, OUTPUT)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    print(f"source_sha256={digest}")
    print(f"sales_rows={count}")
    print(f"staging_csv={OUTPUT}")


if __name__ == "__main__":
    main()
