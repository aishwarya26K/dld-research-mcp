"""Request missing research inputs through the client's MCP elicitation support."""

from fastmcp import Context
from mcp.types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult


def _missing_area() -> dict:
    return {
        "status": "input_required",
        "missing_fields": ["area_or_project"],
        "message": "Provide a Dubai area or project to retrieve recent registered sales.",
    }


def _declined(action: str) -> dict:
    return {
        "status": "input_declined" if action == "decline" else "input_cancelled",
        "message": "Recent sales were not queried because no area or project was provided.",
    }


async def elicit_recent_sales_area(ctx: Context) -> str | dict | InputRequiredResult:
    """Collect a missing area without retaining state or querying the database."""
    request = ctx.request_context
    capabilities = request.session.client_capabilities if request is not None else None
    if capabilities is None or capabilities.elicitation is None:
        return _missing_area()

    if request.protocol_version >= "2026-07-28":
        responses = ctx.input_responses
        if responses is None:
            return InputRequiredResult(
                result_type="input_required",
                input_requests={"area": ElicitRequest(
                    method="elicitation/create",
                    params=ElicitRequestFormParams(
                        message="Which Dubai area should the recent DLD sales cover?",
                        requested_schema={
                            "type": "object",
                            "properties": {"area": {"type": "string", "minLength": 1,
                                                    "maxLength": 100}},
                            "required": ["area"],
                        },
                    ),
                )},
            )
        answer = responses.get("area")
        if answer is None:
            return _missing_area()
        if answer.action != "accept":
            return _declined(answer.action)
        area = answer.content.get("area") if isinstance(answer.content, dict) else None
    else:
        answer = await ctx.elicit(
            "Which Dubai area should the recent DLD sales cover?",
            response_type=str,
            response_title="Dubai area",
        )
        if answer.action != "accept":
            return _declined(answer.action)
        area = answer.data

    if not isinstance(area, str) or not 1 <= len(area.strip()) <= 100:
        return _missing_area()
    return area.strip()
