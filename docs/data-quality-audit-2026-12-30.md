# DLD sales data quality audit — 30 December 2026

## Scope and provenance

The audit read the local six-month sales staging CSV without changing it or the
database. Its source CSV SHA-256 matched the hash published by the remote
`market://data-source` resource:
`1c0791de73ee9f256e73a7f7f4ed8a25c2b4236071778127b7e644a0caaa8040`.
The staging file contains 71,424 rows dated 17 June–17 December 2026, matching
the remote batch's row count and declared window. The complete machine-readable
results are in `sales_quality_audit_2026-06-17_2026-12-17.json`.

Run the audit again with:

```powershell
py -3.11 scripts/audit_sales_quality.py --output sales_quality_audit_2026-06-17_2026-12-17.json
```

## Findings

| Check | Result | Meaning |
| --- | ---: | --- |
| Values at or below AED 50,000 | 347 rows (0.486%) | Review flag, not proof of a bad registration |
| Values at or below AED 250,000 | 547 rows (0.766%) | Includes 39 Business Bay rows; not verified purchase options |
| Unique transaction numbers | 71,412 | 12 numbers occur twice |
| Missing `usage_name` | 71,424 rows | This field cannot be used for segmentation |
| Missing `project_name` | 5,625 rows | Project-only analyses omit these records |
| Missing `property_subtype` | 958 rows | Subtype-filtered analyses omit these records |

The 12 repeated transaction numbers have the same recorded sale fields in each
pair and differ only in `nearest_metro`. They are separate source rows and are
currently counted twice by database aggregates. Whether the DLD export intends
these as separate records or an export duplication requires source confirmation.

Of the 547 records at or below AED 250,000, 517 have procedure `Sale`; 535 are
marked `Ready`. Low values are concentrated on several days: 81 occur on
1 December, and multiple July/August days each have 20–38. The minimum
recorded value is AED 163.35 for a Dubai Marina flat with 85.72 sqm recorded
area. A completed registration with such a value cannot establish the price of
a whole property or current availability. The export has no ownership-share
field that resolves this question. `total_buyers` and `total_sellers` are zero
for all 71,424 staged rows, so they do not resolve it either.

The low-value screen uses fixed amounts only to find records for review. It is
not an exclusion rule; AED 250,000 may be ordinary for some asset types and
extraordinary for others. The audit therefore removed no rows and made no
claim that any transaction is invalid.

## Product consequences

- `find_budget_options` correctly returns `purchase_options_unavailable`.
- Search and comparable-sale tools may return low-value registrations. Their
  results must keep the registered-sale label and should not be described as
  whole-property prices.
- Area/project counts and medians currently include the 12 repeated-number
  rows. The displayed count is a row count, not a verified unique-sale count.
- Price trend and valuation outputs can be distorted in small cohorts. Before
  presenting either as decision-grade analysis, add cohort-level quality
  diagnostics and a documented policy for handling suspect records. Avoid a
  blanket AED cutoff and avoid silently deleting registrations.
- A future import should retain source-row provenance while explicitly
  resolving repeated transaction numbers; changing the live batch requires
  reimport, count reconciliation, and end-to-end tool verification.

The current six-month batch is a historical research dataset, not an active
listing feed or a verified whole-property transaction-price dataset.
