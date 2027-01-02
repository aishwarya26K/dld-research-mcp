import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult

from dld_mcp.server import mcp
from dld_mcp.elicitation import elicit_recent_sales_area


class ElicitationTests(unittest.TestCase):
    def test_missing_area_is_elicited_on_modern_and_legacy_connections(self):
        async def handler(message, response_type, params, context):
            self.assertIn("Dubai area", message)
            field = next(iter(response_type.__dataclass_fields__))
            return response_type(**{field: "BUSINESS BAY"})

        async def check():
            for mode in ("auto", "legacy"):
                with self.subTest(mode=mode), \
                     patch("dld_mcp.server.search_sales", return_value={"count": 1}) as query:
                    async with Client(mcp, mode=mode, elicitation_handler=handler) as client:
                        result = await client.call_tool("get_recent_sales", {"limit": 1})
                    self.assertEqual(result.data, {"count": 1})
                    self.assertEqual(query.call_count, 1)
                    self.assertEqual(query.call_args.args[0].area, "BUSINESS BAY")
                    self.assertEqual(query.call_args.args[0].limit, 1)
        asyncio.run(check())

    def test_decline_and_cancel_do_not_query(self):
        async def check():
            for mode in ("auto", "legacy"):
                for action in ("decline", "cancel"):
                    async def handler(*_args):
                        return ElicitResult(action=action)

                    with self.subTest(mode=mode, action=action), \
                         patch("dld_mcp.server.search_sales") as query:
                        async with Client(mcp, mode=mode, elicitation_handler=handler) as client:
                            result = await client.call_tool("get_recent_sales")
                        self.assertEqual(result.data["status"],
                                         "input_declined" if action == "decline" else "input_cancelled")
                        query.assert_not_called()
        asyncio.run(check())

    def test_unsupported_client_gets_actionable_result(self):
        async def check():
            for mode in ("auto", "legacy"):
                with self.subTest(mode=mode), \
                     patch("dld_mcp.server.search_sales") as query:
                    async with Client(mcp, mode=mode) as client:
                        result = await client.call_tool("get_recent_sales")
                    self.assertEqual(result.data["status"], "input_required")
                    self.assertEqual(result.data["missing_fields"], ["area_or_project"])
                    query.assert_not_called()
        asyncio.run(check())

    def test_missing_capabilities_object_gets_actionable_result(self):
        context = SimpleNamespace(request_context=SimpleNamespace(
            session=SimpleNamespace(client_capabilities=None)))
        result = asyncio.run(elicit_recent_sales_area(context))
        self.assertEqual(result["status"], "input_required")

    def test_provided_location_skips_elicitation(self):
        async def handler(*_args):
            self.fail("No elicitation should occur when a project is supplied")

        async def check():
            with patch("dld_mcp.server.search_sales", return_value={"count": 1}) as query:
                async with Client(mcp, elicitation_handler=handler) as client:
                    result = await client.call_tool("get_recent_sales", {"project": "AG TOWER"})
                self.assertEqual(result.data["count"], 1)
                self.assertEqual(query.call_args.args[0].project, "AG TOWER")
        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
