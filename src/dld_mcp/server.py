"""Run the DLD research MCP over STDIO."""

from datetime import date
from decimal import Decimal
from typing import Optional

from fastmcp import Context, FastMCP
from fastmcp.server.transforms import PromptsAsTools
from mcp.types import InputRequiredResult
from pydantic import BaseModel, Field, model_validator

from .search import SearchInput, search_transactions as search_sales
from . import analytics
from .resources import register_resources
from .prompts import register_prompts
from .elicitation import elicit_recent_sales_area

mcp = FastMCP("DLD Property Market Research")


class RecentSalesInput(BaseModel):
    area: Optional[str] = Field(None, min_length=1, max_length=100)
    project: Optional[str] = Field(None, min_length=1, max_length=150)
    property_type: Optional[str] = Field(None, min_length=1, max_length=100)
    rooms: Optional[str] = Field(None, min_length=1, max_length=30)
    limit: int = Field(10, ge=1, le=100)
    cursor_date: Optional[str] = None
    cursor_id: Optional[int] = Field(None, gt=0)

    @model_validator(mode="after")
    def require_location(self):
        if not self.area and not self.project:
            raise ValueError("Provide an area or project for recent sales")
        if (self.cursor_date is None) != (self.cursor_id is None):
            raise ValueError("Cursor date and ID must be supplied together")
        return self


@mcp.tool
def search_transactions(
    area: Optional[str] = None,
    project: Optional[str] = None,
    property_type: Optional[str] = None,
    rooms: Optional[str] = None,
    min_price_aed: Optional[Decimal] = None,
    max_price_aed: Optional[Decimal] = None,
    min_area_sqm: Optional[Decimal] = None,
    max_area_sqm: Optional[Decimal] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    limit: int = 20,
    cursor_date: Optional[str] = None,
    cursor_id: Optional[int] = None,
) -> dict:
    """Search completed Dubai Land Department sales, never live listings.

    Set `limit` to the number of transactions the user requests (1–100).
    For example, if the user asks for three sales, call this tool with limit=3.
    Do not fetch a larger page unless the user asks for more results or pagination.
    Filters use exact case-insensitive matches for area, project, subtype, and rooms.
    Prices are AED and area is square metres. Use next_cursor to request the next page.
    """
    filters = SearchInput(
        area=area, project=project, property_type=property_type, rooms=rooms,
        min_price_aed=min_price_aed, max_price_aed=max_price_aed,
        min_area_sqm=min_area_sqm, max_area_sqm=max_area_sqm,
        from_date=from_date, to_date=to_date, limit=limit,
        cursor_date=cursor_date, cursor_id=cursor_id,
    )
    return search_sales(filters)


@mcp.tool
async def get_recent_sales(
    ctx: Context,
    area: Optional[str] = None,
    project: Optional[str] = None,
    property_type: Optional[str] = None,
    rooms: Optional[str] = None,
    limit: int = 10,
    cursor_date: Optional[str] = None,
    cursor_id: Optional[int] = None,
) -> dict | InputRequiredResult:
    """Get the latest completed DLD sales in an area or project.

    Provide at least one of area or project. When both are missing, the server
    asks for an area if the client supports MCP elicitation; otherwise it
    returns a structured request for the missing location. Set limit to the number requested
    by the user (1–100). Results are ordered newest first by registration
    timestamp, then stable row ID. They are completed sales, not live listings.
    `data_through` states the dataset's latest covered date; use next_cursor
    for the next page.
    """
    if not area and not project:
        elicited = await elicit_recent_sales_area(ctx)
        if not isinstance(elicited, str):
            return elicited
        area = elicited
    request = RecentSalesInput(
        area=area, project=project, property_type=property_type, rooms=rooms,
        limit=limit, cursor_date=cursor_date, cursor_id=cursor_id,
    )
    filters = SearchInput(**request.model_dump())
    return search_sales(filters)


@mcp.tool
def find_budget_options(max_price_aed: Decimal = Field(gt=0), area: Optional[str] = None,
                        property_type: Optional[str] = None, limit: int = Field(20, ge=1, le=100)) -> dict:
    """Explain why purchase options cannot be verified from DLD sales alone.

    Returns no price groups or listings. Do not infer options from low recorded
    transaction values; a current listings source is required.
    """
    return analytics.find_budget_options(max_price_aed, area, property_type, limit)


@mcp.tool
def find_comparable_sales(area: str = Field(min_length=1), property_type: str = Field(min_length=1),
                          rooms: str = Field(min_length=1), target_area_sqm: Decimal = Field(gt=0),
                          size_tolerance_pct: Decimal = Field(Decimal('20'), gt=0, le=50),
                          limit: int = Field(20, ge=1, le=100), project: Optional[str] = None,
                          ready_status: Optional[str] = None) -> dict:
    """Find recent completed sales matching area, subtype, rooms, size and optional status."""
    return analytics.find_comparable_sales(area, property_type, rooms, target_area_sqm,
                                           size_tolerance_pct, limit, project, ready_status)


def _compare(kind: str, names: list[str], from_date: Optional[date],
             to_date: Optional[date], property_type: Optional[str]) -> dict:
    if not 2 <= len(names) <= 5 or len({n.strip().casefold() for n in names}) != len(names):
        raise ValueError('Provide 2 to 5 distinct names')
    if any(not n.strip() or len(n) > 150 for n in names):
        raise ValueError('Names must be nonempty and at most 150 characters')
    if from_date and to_date and from_date > to_date:
        raise ValueError('from_date must not exceed to_date')
    return analytics.compare_entities(kind, names, from_date, to_date, property_type)


@mcp.tool
def compare_areas(areas: list[str], from_date: Optional[date] = None,
                  to_date: Optional[date] = None, property_type: Optional[str] = None) -> dict:
    """Compare 2–5 areas using completed sale counts and median prices."""
    return _compare('area', areas, from_date, to_date, property_type)


@mcp.tool
def compare_projects(projects: list[str], from_date: Optional[date] = None,
                     to_date: Optional[date] = None, property_type: Optional[str] = None) -> dict:
    """Compare 2–5 projects using completed sale counts and median prices."""
    return _compare('project', projects, from_date, to_date, property_type)


@mcp.tool
def analyze_price_trends(area: str = Field(min_length=1), property_type: Optional[str] = None,
                         project: Optional[str] = None) -> dict:
    """Return monthly counts and sale-price medians; edge months are partial."""
    return analytics.analyze_price_trends(area, property_type, project)


@mcp.tool
def estimate_property_value(area: str = Field(min_length=1),
                            property_type: str = Field(min_length=1),
                            rooms: str = Field(min_length=1),
                            target_area_sqm: Decimal = Field(gt=0),
                            ready_status: str = Field(description='Ready or Off-Plan; required to avoid mixing markets'),
                            project: Optional[str] = None) -> dict:
    """Estimate an indicative sale-value range from matched registrations, not an appraisal."""
    if ready_status.casefold() not in ('ready', 'off-plan'):
        raise ValueError('ready_status must be Ready or Off-Plan')
    return analytics.estimate_property_value(area, property_type, rooms,
                                             target_area_sqm, project, ready_status)


@mcp.tool
def calculate_purchase_costs(price_aed: Decimal = Field(gt=0),
                             down_payment_pct: Decimal = Field(ge=0, le=100),
                             dld_fee_pct: Decimal = Field(ge=0, le=100),
                             agency_fee_pct: Decimal = Field(ge=0, le=100),
                             mortgage_registration_pct: Decimal = Field(Decimal(0), ge=0, le=100),
                             fixed_fees_aed: Decimal = Field(Decimal(0), ge=0)) -> dict:
    """Calculate cash and acquisition costs using only caller-supplied fee rates."""
    return analytics.calculate_purchase_costs(price_aed, down_payment_pct, dld_fee_pct,
                                              agency_fee_pct, mortgage_registration_pct, fixed_fees_aed)


@mcp.tool
def calculate_mortgage(principal_aed: Decimal = Field(gt=0),
                       annual_interest_rate_pct: Decimal = Field(ge=0, le=100),
                       years: int = Field(ge=1, le=40)) -> dict:
    """Calculate illustrative fixed-rate monthly amortization from caller-supplied terms."""
    return analytics.calculate_mortgage(principal_aed, annual_interest_rate_pct, years)


@mcp.tool
def analyze_rental_yield(area: str = Field(min_length=1),
                         annual_rent_aed: Optional[Decimal] = Field(None, ge=0),
                         purchase_price_aed: Optional[Decimal] = Field(None, gt=0)) -> dict:
    """Calculate gross yield from caller-supplied rent and price, or report missing rental data."""
    if (annual_rent_aed is None) != (purchase_price_aed is None):
        raise ValueError('Provide both annual_rent_aed and purchase_price_aed')
    return analytics.analyze_rental_yield(area, annual_rent_aed, purchase_price_aed)


@mcp.tool
def generate_market_report(area: str = Field(min_length=1),
                           property_type: Optional[str] = None) -> dict:
    """Compile sale counts, medians and monthly trends for a market area."""
    return analytics.generate_market_report(area, property_type)


register_resources(mcp)
register_prompts(mcp)
mcp.add_transform(PromptsAsTools(mcp))


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
