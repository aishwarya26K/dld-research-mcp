import asyncio
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from fastmcp import Client
from pydantic import ValidationError

from dld_mcp.search import SearchInput, build_query
from dld_mcp.server import mcp


class SearchTests(unittest.TestCase):
    def test_parameterized_filters_and_pagination(self):
        value = "Business Bay' OR true --"
        sql, params = build_query(SearchInput(
            area=value, min_price_aed=Decimal("1000000"),
            to_date=date(2026, 12, 17), limit=5,
            cursor_date="2026-12-16T10:00:00", cursor_id=42,
        ))
        self.assertNotIn(value, sql)
        self.assertIn(value, params)
        self.assertIn("order by s.instance_date desc, s.id desc", sql)
        self.assertEqual(params[-1], 6)

    def test_invalid_ranges_and_cursor(self):
        with self.assertRaises(ValidationError):
            SearchInput(min_price_aed=20, max_price_aed=10)
        with self.assertRaises(ValidationError):
            SearchInput(cursor_id=1)
        with self.assertRaises(ValidationError):
            SearchInput(limit=101)

    def test_mcp_tool_is_callable(self):
        async def run():
            with patch("dld_mcp.server.search_sales", return_value={"count": 0, "results": []}) as mocked:
                async with Client(mcp) as client:
                    result = await client.call_tool("search_transactions", {"area": "Business Bay"})
                self.assertEqual(result.data["count"], 0)
                self.assertEqual(mocked.call_args.args[0].area, "Business Bay")
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
