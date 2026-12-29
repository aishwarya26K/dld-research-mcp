"""Validated, read-only search over registered DLD sales."""

import os
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

import psycopg2
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field, field_validator, model_validator


class SearchInput(BaseModel):
    area: Optional[str] = Field(None, min_length=1, max_length=100)
    project: Optional[str] = Field(None, min_length=1, max_length=150)
    property_type: Optional[str] = Field(None, min_length=1, max_length=100)
    rooms: Optional[str] = Field(None, min_length=1, max_length=30)
    min_price_aed: Optional[Decimal] = Field(None, ge=0)
    max_price_aed: Optional[Decimal] = Field(None, ge=0)
    min_area_sqm: Optional[Decimal] = Field(None, ge=0)
    max_area_sqm: Optional[Decimal] = Field(None, ge=0)
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    limit: int = Field(20, ge=1, le=100)
    cursor_date: Optional[str] = None
    cursor_id: Optional[int] = Field(None, gt=0)

    @field_validator("cursor_date")
    @classmethod
    def validate_cursor_date(cls, value):
        if value is not None:
            datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def check_ranges(self):
        for low, high in ((self.min_price_aed, self.max_price_aed),
                          (self.min_area_sqm, self.max_area_sqm),
                          (self.from_date, self.to_date)):
            if low is not None and high is not None and low > high:
                raise ValueError("Minimum must not exceed maximum")
        if (self.cursor_date is None) != (self.cursor_id is None):
            raise ValueError("Cursor date and ID must be supplied together")
        return self


def build_query(filters: SearchInput):
    where = ["s.import_batch_id = (select max(id) from dld.import_batches)"]
    params = []

    def add(sql, value):
        if value is not None:
            where.append(sql)
            params.append(value)

    add("lower(s.area_name) = lower(%s)", filters.area)
    add("lower(s.project_name) = lower(%s)", filters.project)
    add("lower(s.property_subtype) = lower(%s)", filters.property_type)
    add("lower(s.rooms) = lower(%s)", filters.rooms)
    add("s.transaction_value_aed >= %s", filters.min_price_aed)
    add("s.transaction_value_aed <= %s", filters.max_price_aed)
    add("s.actual_area_sqm >= %s", filters.min_area_sqm)
    add("s.actual_area_sqm <= %s", filters.max_area_sqm)
    add("s.instance_date >= %s", filters.from_date)
    if filters.to_date is not None:
        where.append("s.instance_date < %s::date + interval '1 day'")
        params.append(filters.to_date)
    if filters.cursor_date is not None:
        where.append("(s.instance_date, s.id) < (%s::timestamp, %s)")
        params.extend((filters.cursor_date, filters.cursor_id))

    sql = """select s.id, s.transaction_number, s.instance_date, s.area_name,
      s.project_name, s.property_type, s.property_subtype, s.rooms,
      s.transaction_value_aed, s.actual_area_sqm, s.offplan_status,
      b.source_url, b.imported_at, b.window_end
      from dld.sales_transactions s join dld.import_batches b on b.id=s.import_batch_id
      where """ + " and ".join(where) + " order by s.instance_date desc, s.id desc limit %s"
    params.append(filters.limit + 1)
    return sql, params


def search_transactions(filters: SearchInput):
    dsn = os.environ.get("DLD_DATABASE_URL")
    if not dsn:
        raise RuntimeError("DLD_DATABASE_URL is required")
    sql, params = build_query(filters)
    with psycopg2.connect(dsn, connect_timeout=10, sslmode="require") as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("set transaction read only")
            cur.execute("set local statement_timeout = '15s'")
            cur.execute(sql, params)
            rows = cur.fetchall()
    has_more = len(rows) > filters.limit
    rows = rows[:filters.limit]
    results = []
    for row in rows:
        results.append({
            "id": row["id"],
            "transaction_number": row["transaction_number"],
            "transaction_date": row["instance_date"].isoformat(),
            "area": row["area_name"],
            "project": row["project_name"],
            "property_type": row["property_type"],
            "property_subtype": row["property_subtype"],
            "rooms": row["rooms"],
            "sale_price_aed": str(row["transaction_value_aed"]),
            "area_sqm": str(row["actual_area_sqm"]) if row["actual_area_sqm"] is not None else None,
            "offplan_status": row["offplan_status"],
            "source_url": row["source_url"],
        })
    cursor = None
    if has_more and rows:
        cursor = {"cursor_date": rows[-1]["instance_date"].isoformat(),
                  "cursor_id": rows[-1]["id"]}
    return {"record_type": "completed DLD registered sale, not an active listing",
            "data_through": rows[0]["window_end"].isoformat() if rows else None,
            "count": len(results), "results": results, "next_cursor": cursor}
