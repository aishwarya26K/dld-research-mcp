"""Exercise get_recent_sales with a real MCP elicitation-capable client."""

import argparse
import asyncio
import os
from pathlib import Path

from fastmcp import Client
from fastmcp.client.auth import OAuth
from fastmcp.client.elicitation import ElicitResult
from fastmcp.client.transports import StdioTransport


ROOT = Path(__file__).resolve().parents[1]
REMOTE_URL = "https://dld-research-mcp.onrender.com/mcp"


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", action="store_true", help="Use the approved Render OAuth client")
    parser.add_argument("--area", help="Answer the elicitation automatically; otherwise ask in the terminal")
    args = parser.parse_args()

    async def answer(message, response_type, _params, _context):
        print(f"MCP elicitation: {message}")
        area = args.area if args.area is not None else await asyncio.to_thread(input, "Dubai area: ")
        area = area.strip()
        if not 1 <= len(area) <= 100:
            return ElicitResult(action="decline")
        field = next(iter(response_type.__dataclass_fields__))
        return response_type(**{field: area})

    if args.remote:
        client_id = os.environ.get("DLD_TEST_OAUTH_CLIENT_ID")
        if not client_id:
            parser.error("Set DLD_TEST_OAUTH_CLIENT_ID to the approved Python OAuth client ID")
        transport = REMOTE_URL
        auth = OAuth(client_id=client_id, callback_port=63609)
    else:
        transport = StdioTransport(
            "powershell.exe", ["-NoProfile", "-File", str(ROOT / "scripts" / "launch_mcp.ps1")],
            cwd=str(ROOT),
        )
        auth = None

    async with Client(transport, auth=auth, elicitation_handler=answer, timeout=60) as client:
        result = await client.call_tool("get_recent_sales", {"limit": 1})
    if result.is_error or result.data.get("count") != 1:
        raise RuntimeError(f"Recent-sales test did not return one sale: {result.data}")
    sale = result.data["results"][0]
    print(f"MCP result: {sale['transaction_number']} in {sale['area']} "
          f"({result.data['record_type']})")


if __name__ == "__main__":
    asyncio.run(main())
