"""Reusable host instructions for DLD research workflows."""

from fastmcp import FastMCP


def register_prompts(mcp: FastMCP) -> None:
    @mcp.prompt(name="analyze-my-budget",
                description="Research registered sales within a budget without claiming live availability")
    def analyze_my_budget(max_budget_aed: int, area: str = "", property_type: str = "") -> str:
        if max_budget_aed <= 0:
            raise ValueError("max_budget_aed must be positive")
        return (
            f"Research completed DLD registered sales up to AED {max_budget_aed:,}. "
            f"Area: {area or 'ask the user'}. Property subtype: {property_type or 'any'}. "
            "Use search_transactions for historical registrations and market://methodology for limits. "
            "Do not describe any sale as an available property or verified whole-property purchase option. "
            "If the user asks what they can buy now, explain that current listings data is required."
        )

    @mcp.prompt(name="compare-investment-areas",
                description="Compare DLD area sales and separate sales evidence from rental assumptions")
    def compare_investment_areas(areas: str, objective: str = "") -> str:
        if not areas.strip():
            raise ValueError("areas is required")
        return (
            f"Compare these Dubai areas using completed DLD sales: {areas}. "
            f"Objective: {objective or 'ask the user if needed'}. "
            "Use compare_areas and, for time context, analyze_price_trends. "
            "Read market://data-source, state its coverage, and note partial edge months. "
            "Do not infer rental yield without caller-supplied rent or another authorized rental source."
        )

    @mcp.prompt(name="estimate-property-price",
                description="Guide an indicative comparable-sales estimate, not an appraisal")
    def estimate_property_price(area: str, property_type: str, rooms: str,
                                target_area_sqm: float, ready_status: str) -> str:
        if not area.strip() or not property_type.strip() or not rooms.strip() or target_area_sqm <= 0:
            raise ValueError("Area, subtype, rooms and positive size are required")
        if ready_status.casefold() not in {"ready", "off-plan"}:
            raise ValueError("ready_status must be Ready or Off-Plan")
        return (
            f"Estimate an indicative registered-sale range for a {rooms} {property_type} "
            f"in {area}, {target_area_sqm:g} square metres, status {ready_status}. "
            "Call find_comparable_sales and estimate_property_value with these criteria. "
            "Explain sample size, dates and limitations. Do not call this an appraisal or current asking price."
        )

    @mcp.prompt(name="prepare-investment-report",
                description="Assemble a cited sales research report without invented listings or rates")
    def prepare_investment_report(area: str, objective: str = "") -> str:
        if not area.strip():
            raise ValueError("area is required")
        return (
            f"Prepare a Dubai registered-sales research report for {area}. "
            f"Objective: {objective or 'general market research'}. "
            "Read market://data-source and market://methodology, then call generate_market_report. "
            "Include provenance, coverage, counts, medians and partial-month caveats. "
            "Use calculate_purchase_costs or analyze_rental_yield only when the user supplies the needed rates or rent. "
            "Never imply that historical sales are active listings."
        )

    @mcp.prompt(name="explain-market-trends",
                description="Explain monthly registered-sales trends with coverage and mix caveats")
    def explain_market_trends(area: str, property_type: str = "") -> str:
        if not area.strip():
            raise ValueError("area is required")
        return (
            f"Explain monthly completed DLD sales in {area}"
            f"{f' for {property_type}' if property_type else ''}. "
            "Call analyze_price_trends and read market://methodology. "
            "Report sales counts and medians, note June and December are partial months, "
            "and treat changes in transaction mix as a possible explanation rather than a proven cause."
        )
