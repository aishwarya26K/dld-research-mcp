"""Read-only market analytics over completed DLD sale registrations."""

import os
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

import psycopg2
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field, model_validator

SOURCE_NOTE = "Completed DLD registered sales, not active listings or asking prices."


def _query(sql: str, params: tuple | list = ()) -> list[dict]:
    dsn = os.environ.get("DLD_DATABASE_URL")
    if not dsn:
        raise RuntimeError("DLD_DATABASE_URL is required")
    with psycopg2.connect(dsn, connect_timeout=10, sslmode="require") as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("set transaction read only")
            cursor.execute("set local statement_timeout = '15s'")
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]


def _latest_batch() -> dict:
    rows = _query("""select id, source_file, source_sha256, imported_at,
        window_start, window_end, row_count, source_url
        from dld.import_batches order by id desc limit 1""")
    if not rows:
        raise RuntimeError("No DLD import is available")
    return rows[0]


def _money(value: Decimal | None) -> str | None:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if value is not None else None


def _context(batch: dict) -> dict:
    return {"record_type": SOURCE_NOTE,
            "coverage_start": batch["window_start"].isoformat() if batch.get("window_start") else None,
            "data_through": batch["window_end"].isoformat(),
            "source_url": batch["source_url"]}


class AreaProjectInput(BaseModel):
    area: str | None = Field(None, min_length=1, max_length=100)
    project: str | None = Field(None, min_length=1, max_length=150)

    @model_validator(mode="after")
    def require_location(self):
        if not self.area and not self.project:
            raise ValueError("Provide area or project")
        return self


def _location_clause(area: str | None, project: str | None):
    parts, params = [], []
    if area:
        parts.append("lower(s.area_name) = lower(%s)")
        params.append(area)
    if project:
        parts.append("lower(s.project_name) = lower(%s)")
        params.append(project)
    return " and ".join(parts), params


def find_budget_options(max_price_aed: Decimal, area: str | None = None,
                        property_type: str | None = None, limit: int = 20) -> dict:
    batch = _latest_batch()
    return {**_context(batch), "requested_budget_aed": _money(max_price_aed),
            "area": area, "property_type": property_type,
            "status": "purchase_options_unavailable",
            "verified_purchase_options": False,
            "reason": "This source contains registered transactions, not available listings. Recorded values cannot be verified as whole-property purchase prices from the available fields. A current listings source and whole-property validation are required to find purchase options within a budget."}


def find_comparable_sales(area: str, property_type: str, rooms: str,
                          target_area_sqm: Decimal, size_tolerance_pct: Decimal = Decimal("20"),
                          limit: int = 20, project: str | None = None,
                          ready_status: str | None = None) -> dict:
    batch = _latest_batch()
    lower = target_area_sqm * (Decimal(1) - size_tolerance_pct / 100)
    upper = target_area_sqm * (Decimal(1) + size_tolerance_pct / 100)
    where = ["s.import_batch_id = %s", "lower(s.area_name)=lower(%s)",
             "lower(s.property_subtype)=lower(%s)", "lower(s.rooms)=lower(%s)",
             "s.actual_area_sqm between %s and %s"]
    params: list = [batch["id"], area, property_type, rooms, lower, upper]
    if project:
        where.append("lower(s.project_name)=lower(%s)")
        params.append(project)
    if ready_status:
        where.append("lower(s.offplan_status)=lower(%s)")
        params.append(ready_status)
    sql = """select s.transaction_number, s.instance_date, s.area_name,
        s.project_name, s.property_subtype, s.rooms, s.offplan_status,
        s.actual_area_sqm, s.transaction_value_aed
        from dld.sales_transactions s where """ + " and ".join(where) + """
        order by s.instance_date desc, s.id desc limit %s"""
    rows = _query(sql, [*params, limit])
    for row in rows:
        row["instance_date"] = row["instance_date"].isoformat()
        row["actual_area_sqm"] = str(row["actual_area_sqm"])
        row["transaction_value_aed"] = _money(row["transaction_value_aed"])
    return {**_context(batch), "criteria": {"area": area, "project": project,
            "property_type": property_type, "rooms": rooms, "target_area_sqm": str(target_area_sqm),
            "size_tolerance_pct": str(size_tolerance_pct), "ready_status": ready_status},
            "count": len(rows), "results": rows}


def compare_entities(kind: str, names: list[str], from_date: date | None = None,
                     to_date: date | None = None, property_type: str | None = None) -> dict:
    if kind not in ("area", "project"):
        raise ValueError("Invalid comparison kind")
    batch = _latest_batch()
    column = "s.area_name" if kind == "area" else "s.project_name"
    where = ["s.import_batch_id = %s", f"lower({column}) = any(%s)"]
    params: list = [batch["id"], [name.lower() for name in names]]
    if from_date:
        where.append("s.instance_date >= %s")
        params.append(from_date)
    if to_date:
        where.append("s.instance_date < %s::date + interval '1 day'")
        params.append(to_date)
    if property_type:
        where.append("lower(s.property_subtype)=lower(%s)")
        params.append(property_type)
    # DLD labels can differ only by case. Aggregate on the same normalized
    # key used by the filter so a requested area or project has one total.
    sql = f"""select lower({column}) as name, count(*)::integer as sales_count,
        percentile_cont(0.5) within group (order by s.transaction_value_aed) as median_price_aed,
        percentile_cont(0.5) within group
          (order by s.transaction_value_aed / nullif(s.actual_area_sqm,0))
          filter (where s.actual_area_sqm > 0) as median_price_per_sqm_aed,
        min(s.instance_date)::date as first_sale_date,
        max(s.instance_date)::date as last_sale_date
        from dld.sales_transactions s where {' and '.join(where)}
        group by lower({column}) order by lower({column})"""
    rows = _query(sql, params)
    by_name = {row["name"].lower(): row for row in rows}
    comparisons = []
    for name in names:
        row = by_name.get(name.lower())
        comparisons.append({"name": name, "sales_count": row["sales_count"] if row else 0,
            "median_price_aed": _money(Decimal(str(row["median_price_aed"]))) if row else None,
            "median_price_per_sqm_aed": _money(Decimal(str(row["median_price_per_sqm_aed"])))
                if row and row["median_price_per_sqm_aed"] is not None else None,
            "first_sale_date": row["first_sale_date"].isoformat() if row else None,
            "last_sale_date": row["last_sale_date"].isoformat() if row else None})
    return {**_context(batch), "comparison_type": kind, "comparisons": comparisons,
            "methodology": "Medians use registered sale values; price per sqm excludes zero or missing area."}


def analyze_price_trends(area: str, property_type: str | None = None,
                         project: str | None = None) -> dict:
    batch = _latest_batch()
    where = ["s.import_batch_id=%s", "lower(s.area_name)=lower(%s)"]
    params: list = [batch["id"], area]
    if property_type:
        where.append("lower(s.property_subtype)=lower(%s)")
        params.append(property_type)
    if project:
        where.append("lower(s.project_name)=lower(%s)")
        params.append(project)
    sql = """select date_trunc('month',s.instance_date)::date as month,
        count(*)::integer as sales_count,
        percentile_cont(0.5) within group (order by s.transaction_value_aed) as median_price_aed,
        percentile_cont(0.5) within group
          (order by s.transaction_value_aed / nullif(s.actual_area_sqm,0))
          filter (where s.actual_area_sqm > 0) as median_price_per_sqm_aed
        from dld.sales_transactions s where """ + " and ".join(where) + """
        group by date_trunc('month',s.instance_date)::date order by month"""
    rows = _query(sql, params)
    months = [{"month": row["month"].isoformat(), "sales_count": row["sales_count"],
               "median_price_aed": _money(Decimal(str(row["median_price_aed"]))),
               "median_price_per_sqm_aed": _money(Decimal(str(row["median_price_per_sqm_aed"])))
                  if row["median_price_per_sqm_aed"] is not None else None} for row in rows]
    return {**_context(batch), "area": area, "project": project,
            "property_type": property_type, "months": months,
            "methodology": "Monthly medians of registered sales; June and December may be partial months. Mix changes can affect trends."}


def estimate_property_value(area: str, property_type: str, rooms: str,
                            target_area_sqm: Decimal, project: str | None = None,
                            ready_status: str | None = None) -> dict:
    matches = find_comparable_sales(area, property_type, rooms, target_area_sqm,
                                    limit=100, project=project, ready_status=ready_status)
    values = sorted(Decimal(row["transaction_value_aed"]) / Decimal(row["actual_area_sqm"])
                    for row in matches["results"] if Decimal(row["actual_area_sqm"]) > 0)
    if len(values) < 5:
        return {**{key: matches[key] for key in ("record_type", "data_through", "source_url")},
                "status": "insufficient_comparables", "sample_size": len(values),
                "minimum_required": 5, "estimated_value_aed": None,
                "methodology": "Requires at least five matched sales."}
    def quantile(fraction: Decimal) -> Decimal:
        position = (len(values) - 1) * fraction
        lower = int(position)
        upper = min(lower + 1, len(values) - 1)
        weight = position - lower
        return values[lower] * (1 - weight) + values[upper] * weight
    return {**{key: matches[key] for key in ("record_type", "data_through", "source_url")},
            "status": "estimate_available", "sample_size": len(values),
            "estimated_value_aed": {"low": _money(quantile(Decimal("0.25")) * target_area_sqm),
                "mid": _money(quantile(Decimal("0.50")) * target_area_sqm),
                "high": _money(quantile(Decimal("0.75")) * target_area_sqm)},
            "methodology": "25th, 50th and 75th percentile sale price per sqm from up to 100 most recent comparable registrations, multiplied by target area. Matches use the same area, subtype and rooms, with size within 20%; optional project and ready status filters. Indicative research estimate, not an appraisal or current asking price."}


def calculate_purchase_costs(price_aed: Decimal, down_payment_pct: Decimal,
                             dld_fee_pct: Decimal, agency_fee_pct: Decimal,
                             mortgage_registration_pct: Decimal = Decimal(0),
                             fixed_fees_aed: Decimal = Decimal(0)) -> dict:
    deposit = price_aed * down_payment_pct / 100
    mortgage = price_aed - deposit
    dld_fee = price_aed * dld_fee_pct / 100
    agency_fee = price_aed * agency_fee_pct / 100
    mortgage_fee = mortgage * mortgage_registration_pct / 100
    fees = dld_fee + agency_fee + mortgage_fee + fixed_fees_aed
    return {"price_aed": _money(price_aed), "down_payment_aed": _money(deposit),
            "mortgage_principal_aed": _money(mortgage), "dld_fee_aed": _money(dld_fee),
            "agency_fee_aed": _money(agency_fee), "mortgage_registration_aed": _money(mortgage_fee),
            "fixed_fees_aed": _money(fixed_fees_aed), "total_fees_aed": _money(fees),
            "estimated_cash_needed_aed": _money(deposit + fees),
            "total_acquisition_cost_aed": _money(price_aed + fees),
            "assumptions": {"down_payment_pct": str(down_payment_pct),
                "dld_fee_pct": str(dld_fee_pct), "agency_fee_pct": str(agency_fee_pct),
                "mortgage_registration_pct": str(mortgage_registration_pct)},
            "note": "User-supplied rates only; confirm current fees and eligibility with relevant providers."}


def calculate_mortgage(principal_aed: Decimal, annual_interest_rate_pct: Decimal,
                       years: int) -> dict:
    months = years * 12
    monthly_rate = annual_interest_rate_pct / Decimal(1200)
    payment = (principal_aed / months if monthly_rate == 0 else
               principal_aed * monthly_rate / (1 - (1 + monthly_rate) ** (-months)))
    total = payment * months
    return {"principal_aed": _money(principal_aed), "annual_interest_rate_pct": str(annual_interest_rate_pct),
            "years": years, "monthly_payment_aed": _money(payment),
            "total_paid_aed": _money(total), "total_interest_aed": _money(total - principal_aed),
            "note": "Illustrative fixed-rate amortization using user-supplied rate; excludes lender fees, insurance and rate changes."}


def analyze_rental_yield(area: str, annual_rent_aed: Decimal | None = None,
                         purchase_price_aed: Decimal | None = None) -> dict:
    batch = _latest_batch()
    if annual_rent_aed is not None and purchase_price_aed is not None:
        return {**_context(batch), "area": area, "status": "user_inputs_calculated",
                "annual_rent_aed": _money(annual_rent_aed),
                "purchase_price_aed": _money(purchase_price_aed),
                "gross_yield_pct": str((annual_rent_aed / purchase_price_aed * 100).quantize(Decimal('0.01'))),
                "reason": "Gross yield from caller-supplied rent and purchase price; no rental transactions are in this dataset. Excludes vacancy, fees, maintenance and financing."}
    return {**_context(batch), "area": area, "status": "rental_data_unavailable",
            "gross_yield_pct": None,
            "reason": "The current project contains DLD sale registrations only. A validated rental dataset is required."}


def generate_market_report(area: str, property_type: str | None = None) -> dict:
    comparison = compare_entities("area", [area], property_type=property_type)
    trends = analyze_price_trends(area, property_type=property_type)
    return {"report_type": "structured_market_data", "area": area,
            "property_type": property_type, "comparison": comparison["comparisons"][0],
            "monthly_trends": trends["months"], "data_through": comparison["data_through"],
            "source_url": comparison["source_url"], "record_type": SOURCE_NOTE,
            "limitations": ["Registered sales are not active listings.",
                            "This dataset contains no rental contracts or listing photos.",
                            "Partial months and changes in transaction mix can affect trends."]}
