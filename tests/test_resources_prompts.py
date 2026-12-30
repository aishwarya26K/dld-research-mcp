import asyncio
import json
import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch

from fastmcp import Client

from dld_mcp import analytics
from dld_mcp.server import mcp


BATCH = {'id': 7, 'window_start': date(2026, 6, 17),
         'window_end': date(2026, 12, 17), 'source_url': 'https://example.com/dld',
         'source_file': 'sales.csv', 'source_sha256': 'abc123',
         'imported_at': datetime(2026, 12, 18), 'row_count': 71424}


class ResourcePromptTests(unittest.TestCase):
    def test_discovery_and_prompt_boundary(self):
        async def check():
            async with Client(mcp) as client:
                resources = {str(item.uri) for item in await client.list_resources()}
                templates = {item.uri_template for item in await client.list_resource_templates()}
                prompts = {item.name for item in await client.list_prompts()}
                self.assertEqual(resources, {'market://summary', 'market://methodology',
                                             'market://data-source'})
                self.assertEqual(templates, {'transaction://{transaction_id}',
                                             'area://{area_slug}', 'project://{project_slug}'})
                self.assertEqual(len(prompts), 5)
                result = await client.get_prompt('analyze-my-budget',
                                                 {'max_budget_aed': 250000})
                body = result.messages[0].content.text
                self.assertIn('current listings data is required', body)
                self.assertIn('search_transactions', body)
                wrapped = await client.call_tool('get_prompt', {
                    'name': 'analyze-my-budget',
                    'arguments': {'max_budget_aed': '250000', 'area': 'BUSINESS BAY'},
                })
                self.assertIn('BUSINESS BAY', json.loads(wrapped.data)['messages'][0]['content'])
        asyncio.run(check())

    def test_source_resource_reports_batch_provenance(self):
        async def check():
            with patch.object(analytics, '_latest_batch', return_value=BATCH):
                async with Client(mcp) as client:
                    body = json.loads((await client.read_resource('market://data-source'))[0].text)
            self.assertEqual(body['imported_sales_count'], 71424)
            self.assertEqual(body['coverage_start'], '2026-06-17')
            self.assertEqual(body['source_sha256'], 'abc123')
        asyncio.run(check())

    def test_area_resource_resolves_slug_with_parameterized_latest_batch_query(self):
        async def check():
            with patch.object(analytics, '_latest_batch', return_value=BATCH), \
                 patch.object(analytics, '_query', side_effect=[
                     [{'name': 'BUSINESS BAY'}],
                     [{'sales_count': 2755, 'median_sale_price_aed': Decimal('2000000'),
                       'first_sale_date': date(2026, 6, 17),
                       'last_sale_date': date(2026, 12, 17)}]]) as query:
                async with Client(mcp) as client:
                    body = json.loads((await client.read_resource('area://business-bay'))[0].text)
            self.assertEqual(body['sales_count'], 2755)
            self.assertEqual(body['name'], 'BUSINESS BAY')
            self.assertEqual(body['median_sale_price_aed'], '2000000')
            self.assertEqual(query.call_args_list[0].args[1], (7, 'business-bay'))
            self.assertEqual(query.call_args_list[1].args[1], (7, 'BUSINESS BAY'))
        asyncio.run(check())

    def test_ambiguous_slug_is_rejected(self):
        async def check():
            with patch.object(analytics, '_latest_batch', return_value=BATCH), \
                 patch.object(analytics, '_query', return_value=[
                     {'name': 'A-B'}, {'name': 'A B'}]):
                async with Client(mcp) as client:
                    with self.assertRaisesRegex(Exception, 'Ambiguous'):
                        await client.read_resource('project://a-b')
        asyncio.run(check())

    def test_transaction_resource_does_not_choose_duplicate_record(self):
        async def check():
            with patch.object(analytics, '_latest_batch', return_value=BATCH), \
                 patch.object(analytics, '_query', return_value=[
                     {'transaction_number': '11-1-2026'},
                     {'transaction_number': '11-1-2026'}]):
                async with Client(mcp) as client:
                    with self.assertRaisesRegex(Exception, 'not unique'):
                        await client.read_resource('transaction://11-1-2026')
        asyncio.run(check())
