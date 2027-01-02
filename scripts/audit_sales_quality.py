"""Audit a DLD sales staging CSV without changing or excluding source records."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
START = date(2026, 6, 17)
END = date(2026, 12, 17)
SCREENING_AMOUNTS = (Decimal("50000"), Decimal("250000"))
REQUIRED = {
    "source_row_number", "transaction_number", "instance_date", "area_name",
    "procedure_name", "transaction_value_aed", "actual_area_sqm",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit(source: Path, staging: Path) -> dict:
    """Return source-linked diagnostics; thresholds are flags, not validity rules."""
    if not source.is_file() or not staging.is_file():
        raise FileNotFoundError("Both source and staging CSVs must exist")
    bands = {amount: Counter() for amount in SCREENING_AMOUNTS}
    screened_months = {amount: Counter() for amount in SCREENING_AMOUNTS}
    screened_days = {amount: Counter() for amount in SCREENING_AMOUNTS}
    months = Counter()
    missing = Counter()
    transaction_groups = defaultdict(list)
    source_rows = set()
    count = 0
    first_date = last_date = None
    with staging.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if not REQUIRED.issubset(reader.fieldnames or []):
            raise ValueError("Staging CSV is missing required columns")
        for row in reader:
            count += 1
            try:
                row_number = int(row["source_row_number"])
                when = datetime.fromisoformat(row["instance_date"]).date()
                price = Decimal(row["transaction_value_aed"])
                area = Decimal(row["actual_area_sqm"]) if row["actual_area_sqm"] else None
            except (ValueError, InvalidOperation) as exc:
                raise ValueError(f"Invalid value in staging row {count + 1}") from exc
            if row_number <= 1 or row_number in source_rows:
                raise ValueError(f"Invalid or repeated source row number: {row_number}")
            source_rows.add(row_number)
            if (not START <= when <= END or not price.is_finite() or price <= 0
                    or not row["transaction_number"] or not row["area_name"]):
                raise ValueError(f"Staging row {count + 1} violates the import contract")
            if area is not None and (not area.is_finite() or area <= 0):
                raise ValueError(f"Nonpositive actual area in staging row {count + 1}")
            first_date = min(first_date, when) if first_date else when
            last_date = max(last_date, when) if last_date else when
            month = when.strftime("%Y-%m")
            months[month] += 1
            for field, value in row.items():
                if not value:
                    missing[field] += 1
            transaction_groups[row["transaction_number"]].append(row)
            for amount in SCREENING_AMOUNTS:
                if price <= amount:
                    bands[amount]["records"] += 1
                    bands[amount][f"procedure:{row['procedure_name']}"] += 1
                    bands[amount][f"subtype:{row['property_subtype']}"] += 1
                    bands[amount][f"area:{row['area_name']}"] += 1
                    screened_months[amount][month] += 1
                    screened_days[amount][when.isoformat()] += 1

    duplicate_groups = []
    for number, rows in transaction_groups.items():
        if len(rows) < 2:
            continue
        varying = sorted(field for field in rows[0]
                         if field != "source_row_number" and
                         len({row[field] for row in rows}) > 1)
        duplicate_groups.append({
            "transaction_number": number,
            "source_rows": [int(row["source_row_number"]) for row in rows],
            "varying_fields": varying,
        })
    duplicate_groups.sort(key=lambda group: group["transaction_number"])
    screenings = {}
    for amount in SCREENING_AMOUNTS:
        counters = bands[amount]
        screenings[str(amount)] = {
            "records": counters["records"],
            "percent_of_rows": round(100 * counters["records"] / count, 3) if count else 0,
            "procedures": dict(sorted((key[10:], value) for key, value in counters.items()
                                      if key.startswith("procedure:"))),
            "subtypes": dict(sorted((key[8:], value) for key, value in counters.items()
                                    if key.startswith("subtype:"))),
            "top_areas": screened_area_top(counters),
            "by_month": dict(sorted(screened_months[amount].items())),
            "top_days": dict(screened_days[amount].most_common(10)),
        }
    return {
        "source_sha256": _sha256(source),
        "staging_sha256": _sha256(staging),
        "coverage_start": START.isoformat(),
        "coverage_end": END.isoformat(),
        "observed_first_date": first_date.isoformat() if first_date else None,
        "observed_last_date": last_date.isoformat() if last_date else None,
        "rows": count,
        "unique_transaction_numbers": len(transaction_groups),
        "duplicate_transaction_groups": duplicate_groups,
        "rows_by_month": dict(sorted(months.items())),
        "missing_fields": dict(sorted(missing.items())),
        "low_value_screening_aed": screenings,
        "interpretation": "Low amounts and repeated transaction numbers are review flags, not proof of invalid sales. No records were removed.",
    }


def screened_area_top(counters: Counter) -> dict:
    return dict(sorted(((key[5:], value) for key, value in counters.items()
                        if key.startswith("area:")), key=lambda item: (-item[1], item[0]))[:10])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "transactions-2026-12-17.csv")
    parser.add_argument("--staging", type=Path, default=ROOT / "sales_staging_2026-06-17_2026-12-17.csv")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.source, args.staging)
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
