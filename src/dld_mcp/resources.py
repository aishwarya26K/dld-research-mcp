"""Read-only MCP resources for the latest imported DLD sales batch."""

import re
from datetime import date, datetime
from decimal import Decimal

from fastmcp import FastMCP

from . import analytics

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_TRANSACTION = re.compile(r"[A-Za-z0-9-]{1,80}\Z")


def _json_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _record(row: dict) -> dict:
    return {key: _json_value(value) for key, value in row.items()}


def _entity_summary(kind: str, slug: str) -> dict:
    if not _SLUG.fullmatch(slug) or len(slug) > 150:
        raise ValueError("Invalid resource slug")
    batch = analytics._latest_batch()
    column = "area_name" if kind == "area" else "project_name"
    # Resolve the slug once and reject collisions. Query results are bounded to
    # the latest batch and the slug is never interpolated into SQL.
    labels = analytics._query(
        f"""select min({column}) as name from dld.sales_transactions
            where import_batch_id = %s and {column} is not null
              and trim(both '-' from regexp_replace(lower({column}), '[^a-z0-9]+', '-', 'g')) = %s
            group by lower({column}) limit 2""", (batch["id"], slug))
    if not labels:
        raise ValueError(f"No {kind} found for this slug")
    if len(labels) > 1:
        raise ValueError(f"Ambiguous {kind} slug; use an unambiguous name")
    name = labels[0]["name"]
    where = f"lower(s.{column}) = lower(%s)"
    rows = analytics._query(
        f"""select count(*)::integer as sales_count,
            percentile_cont(0.5) within group (order by s.transaction_value_aed) as median_sale_price_aed,
            min(s.instance_date)::date as first_sale_date,
            max(s.instance_date)::date as last_sale_date
            from dld.sales_transactions s
            where s.import_batch_id = %s and {where}""", (batch["id"], name))
    return {**analytics._context(batch), "resource_type": f"{kind}_summary",
            "name": name, "slug": slug, **_record(rows[0])}


def register_resources(mcp: FastMCP) -> None:
    @mcp.resource("market://data-source", mime_type="application/json",
                  description="DLD source, import provenance and coverage for the current sales batch")
    def data_source() -> dict:
        batch = analytics._latest_batch()
        return {**analytics._context(batch), "resource_type": "data_source",
                "source_file": batch["source_file"], "source_sha256": batch["source_sha256"],
                "imported_at": batch["imported_at"].isoformat(),
                "imported_sales_count": batch["row_count"],
                "limitations": ["Registered sales are not active listings or asking prices.",
                                "No rental contracts or current availability are included."]}

    @mcp.resource("market://methodology", mime_type="application/json",
                  description="Definitions and limitations of DLD market statistics")
    def methodology() -> dict:
        batch = analytics._latest_batch()
        return {**analytics._context(batch), "resource_type": "methodology",
                "currency": "AED", "area_unit": "square metres",
                "median_method": "Median of completed registered sale values in the selected group.",
                "price_per_sqm_method": "Registered sale value divided by recorded actual area; zero or missing area is excluded.",
                "valuation_method": "Indicative comparable-sales range; not an appraisal or asking price.",
                "limitations": ["June and December are partial months in this dataset.",
                                "Property mix can change aggregate medians.",
                                "Some unusually low recorded values may not represent whole-property prices.",
                                "DLD sales alone cannot verify current purchase options or rental yields."]}

    @mcp.resource("market://summary", mime_type="application/json",
                  description="Overall count and median sale price for the current DLD import")
    def market_summary() -> dict:
        batch = analytics._latest_batch()
        rows = analytics._query("""select count(*)::integer as sales_count,
            percentile_cont(0.5) within group (order by transaction_value_aed) as median_sale_price_aed
            from dld.sales_transactions where import_batch_id = %s""", (batch["id"],))
        return {**analytics._context(batch), "resource_type": "market_summary", **_record(rows[0])}

    @mcp.resource("transaction://{transaction_id}", mime_type="application/json",
                  description="One complete registered sale from the latest DLD import, by transaction number")
    def transaction(transaction_id: str) -> dict:
        if not _TRANSACTION.fullmatch(transaction_id):
            raise ValueError("Invalid transaction number")
        batch = analytics._latest_batch()
        rows = analytics._query("""select transaction_number, instance_date,
            procedure_name, offplan_status, freehold_status, usage_name,
            area_name, property_type, property_subtype, transaction_value_aed,
            procedure_area_sqm, actual_area_sqm, rooms, parking, nearest_metro,
            nearest_mall, nearest_landmark, total_buyers, total_sellers,
            master_project, project_name
            from dld.sales_transactions
            where import_batch_id = %s and transaction_number = %s
            order by id limit 2""", (batch["id"], transaction_id))
        if not rows:
            raise ValueError("Transaction not found in the latest import")
        if len(rows) > 1:
            raise ValueError("Transaction number is not unique in the latest import")
        return {**analytics._context(batch), "resource_type": "registered_sale",
                "transaction": _record(rows[0])}

    @mcp.resource("area://{area_slug}", mime_type="application/json",
                  description="Completed sale count and median price for one DLD area slug")
    def area(area_slug: str) -> dict:
        return _entity_summary("area", area_slug)

    @mcp.resource("project://{project_slug}", mime_type="application/json",
                  description="Completed sale count and median price for one DLD project slug")
    def project(project_slug: str) -> dict:
        return _entity_summary("project", project_slug)
