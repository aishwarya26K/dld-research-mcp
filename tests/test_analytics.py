import asyncio
import unittest
from decimal import Decimal
from unittest.mock import patch

from fastmcp import Client

from dld_mcp import analytics
from dld_mcp.server import _compare, mcp


class AnalyticsTests(unittest.TestCase):
    def test_purchase_costs_account_for_mortgage_and_fees(self):
        result = analytics.calculate_purchase_costs(
            Decimal('1000000'), Decimal('20'), Decimal('4'), Decimal('2'),
            Decimal('0.25'), Decimal('500'))
        self.assertEqual(result['mortgage_principal_aed'], '800000.00')
        self.assertEqual(result['total_fees_aed'], '62500.00')
        self.assertEqual(result['estimated_cash_needed_aed'], '262500.00')

    def test_zero_interest_mortgage(self):
        result = analytics.calculate_mortgage(Decimal('120000'), Decimal('0'), 10)
        self.assertEqual(result['monthly_payment_aed'], '1000.00')
        self.assertEqual(result['total_interest_aed'], '0.00')

    def test_rental_yield_uses_explicit_rent_not_sales_data(self):
        batch = {'id': 2, 'window_end': __import__('datetime').date(2026, 12, 17),
                 'source_url': 'source'}
        with patch.object(analytics, '_latest_batch', return_value=batch):
            result = analytics.analyze_rental_yield('Business Bay', Decimal('80000'),
                                                    Decimal('2000000'))
            unavailable = analytics.analyze_rental_yield('Business Bay')
        self.assertEqual(result['gross_yield_pct'], '4.00')
        self.assertEqual(result['status'], 'user_inputs_calculated')
        self.assertIsNone(unavailable['gross_yield_pct'])

    def test_comparison_rejects_duplicate_names_before_query(self):
        with patch.object(analytics, 'compare_entities') as query:
            with self.assertRaises(ValueError):
                _compare('area', ['Business Bay', 'business bay'], None, None, None)
            query.assert_not_called()

    def test_comparison_aggregates_case_variant_labels(self):
        batch = {'id': 2, 'window_end': __import__('datetime').date(2026, 12, 17),
                 'source_url': 'source'}
        row = {'name': 'business bay', 'sales_count': 2755,
               'median_price_aed': Decimal('2000000'),
               'median_price_per_sqm_aed': Decimal('23000'),
               'first_sale_date': __import__('datetime').date(2026, 6, 17),
               'last_sale_date': __import__('datetime').date(2026, 12, 17)}
        with patch.object(analytics, '_latest_batch', return_value=batch), \
             patch.object(analytics, '_query', return_value=[row]) as query:
            result = analytics.compare_entities('area', ['BUSINESS BAY'])
        sql, params = query.call_args.args
        self.assertIn('select lower(s.area_name) as name', sql)
        self.assertIn('group by lower(s.area_name)', sql)
        self.assertEqual(params[1], ['business bay'])
        self.assertEqual(result['comparisons'][0]['sales_count'], 2755)

    def test_comparable_filters_are_parameterized(self):
        batch = {'id': 2, 'window_end': __import__('datetime').date(2026, 12, 17),
                 'source_url': 'source'}
        with patch.object(analytics, '_latest_batch', return_value=batch), \
             patch.object(analytics, '_query', return_value=[]) as query:
            analytics.find_comparable_sales("x' OR 1=1", 'Flat', '1 B/R', Decimal('80'),
                                            project='Tower', ready_status='Ready')
        sql, params = query.call_args.args
        self.assertNotIn("x' OR 1=1", sql)
        self.assertIn("x' OR 1=1", params)
        self.assertIn('Ready', params)

    def test_budget_results_are_not_presented_as_purchase_options(self):
        batch = {'id': 2, 'window_end': __import__('datetime').date(2026, 12, 17),
                 'source_url': 'source'}
        with patch.object(analytics, '_latest_batch', return_value=batch), \
             patch.object(analytics, '_query') as query:
            result = analytics.find_budget_options(Decimal('200000'))
        self.assertFalse(result['verified_purchase_options'])
        self.assertEqual(result['status'], 'purchase_options_unavailable')
        self.assertNotIn('groups', result)
        self.assertNotIn('historical_registration_groups', result)
        query.assert_not_called()

    def test_mcp_exposes_research_and_prompt_tools_and_validates_inputs(self):
        async def check():
            async with Client(mcp) as client:
                names = {tool.name for tool in await client.list_tools()}
                self.assertEqual(len(names), 14)
                self.assertIn('estimate_property_value', names)
                self.assertIn('get_prompt', names)
                result = await client.call_tool('calculate_mortgage', {
                    'principal_aed': 120000, 'annual_interest_rate_pct': 0, 'years': 10})
                self.assertEqual(result.data['monthly_payment_aed'], '1000.00')
                invalid = await client.call_tool('calculate_mortgage', {
                    'principal_aed': -1, 'annual_interest_rate_pct': 0, 'years': 10},
                    raise_on_error=False)
                self.assertTrue(invalid.is_error)
        asyncio.run(check())
