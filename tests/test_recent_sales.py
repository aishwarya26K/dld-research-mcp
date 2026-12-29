import asyncio
import unittest
from unittest.mock import patch

from fastmcp import Client
from pydantic import ValidationError

from dld_mcp.server import RecentSalesInput, mcp


class RecentSalesTests(unittest.TestCase):
    def test_requires_area_or_project(self):
        with self.assertRaises(ValidationError):
            RecentSalesInput(limit=5)

    def test_limit_and_cursor_are_validated(self):
        with self.assertRaises(ValidationError):
            RecentSalesInput(area="Business Bay", limit=101)
        with self.assertRaises(ValidationError):
            RecentSalesInput(area="Business Bay", cursor_id=1)

    def test_mcp_tool_passes_filters_to_search(self):
        async def run():
            with patch("dld_mcp.server.search_sales", return_value={
                "count": 0, "results": [], "next_cursor": None,
            }) as mocked:
                async with Client(mcp) as client:
                    tools = await client.list_tools()
                    self.assertIn("get_recent_sales", [tool.name for tool in tools])
                    result = await client.call_tool("get_recent_sales", {
                        "area": "Business Bay", "limit": 3,
                    })
                self.assertEqual(result.data["count"], 0)
                filters = mocked.call_args.args[0]
                self.assertEqual(filters.area, "Business Bay")
                self.assertEqual(filters.limit, 3)
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
