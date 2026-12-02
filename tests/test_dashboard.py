"""Financial semantics and read-only HTTP integration for the local dashboard."""
from datetime import date
from decimal import Decimal
from importlib.util import find_spec
import os
import unittest
from unittest.mock import patch

if not all(find_spec(name) for name in ('fastapi', 'httpx', 'psycopg_pool')):
    raise unittest.SkipTest('Install the dashboard optional dependencies to run dashboard tests.')

from fastapi.testclient import TestClient
from spartment.dashboard.analytics import summarize, interval_start
from spartment.dashboard.app import app, database
from spartment.dashboard.runtime import close_runtime, publications, connections, PublicationCache
from spartment.stage2_transform.contract import OUTPUT_TABLES


def fixture():
    return {
        'dim_building': [{'building_key': 'a', 'name': 'Main'}, {'building_key': 'b', 'name': 'Annex'}],
        'dim_room': [{'room_key': 'r1', 'building_key': 'a', 'status': 'OCCUPIED', 'is_occupied': True},
                     {'room_key': 'r2', 'building_key': 'b', 'status': 'AVAILABLE', 'is_occupied': False}],
        'dim_tenant': [{'tenant_key': 't1', 'full_name': 'Example Tenant'}],
        'dim_lease': [{'room_key': 'r1', 'tenant_key': 't1', 'is_active': True},
                      {'room_key': 'r1', 'tenant_key': 't1', 'is_active': True}],
        'fact_billing': [
            {'bill_key': 'b1', 'room_key': 'r1', 'tenant_key': 't1', 'billing_period_date': date(2026, 11, 1),
             'due_date': date(2026, 11, 5), 'total_amount': Decimal('100.10'), 'balance': Decimal('60.10')},
            {'bill_key': 'b2', 'room_key': 'r1', 'tenant_key': 't1', 'billing_period_date': date(2026, 12, 1),
             'due_date': date(2026, 12, 1), 'total_amount': Decimal('200'), 'balance': Decimal('200')},
            {'bill_key': 'b3', 'room_key': 'r2', 'tenant_key': 't1', 'billing_period_date': date(2026, 12, 1),
             'due_date': date(2026, 12, 2), 'total_amount': Decimal('50'), 'balance': Decimal('50')},
            {'bill_key': 'b4', 'room_key': 'r1', 'tenant_key': 't1', 'billing_period_date': date(2026, 12, 1),
             'due_date': date(2026, 11, 1), 'total_amount': Decimal('20'), 'balance': Decimal('0')}],
        'fact_payment': [
            {'bill_key': 'b1', 'payment_date': date(2026, 12, 1), 'amount': Decimal('40.00')},
            {'bill_key': 'b4', 'payment_date': date(2027, 1, 1), 'amount': Decimal('20.00')}],
    }


class AnalyticsTests(unittest.TestCase):
    def calculate(self, **kw):
        return summarize(fixture(), date(2026, 12, 2), date(2026, 12, 1), **kw)

    def test_separate_payment_and_bill_periods(self):
        k = self.calculate()['kpis']
        self.assertEqual(k['billed'], Decimal('270'))
        self.assertEqual(k['collected'], Decimal('40.00'))
        self.assertEqual(k['outstanding'], Decimal('250'))

    def test_overdue_requires_positive_balance_and_strictly_past_due(self):
        result = self.calculate()
        self.assertEqual(result['kpis']['overdue'], Decimal('200'))
        self.assertEqual(result['risk'][0]['bills'], 1)
        self.assertEqual(result['aging'][0]['value'], Decimal('200'))

    def test_occupancy_and_distinct_active_tenants(self):
        k = self.calculate()['kpis']
        self.assertEqual(k['occupancy'], 50)
        self.assertEqual(k['active_tenants'], 1)

    def test_building_filter_scopes_payments_through_bills(self):
        k = self.calculate(building='b')['kpis']
        self.assertEqual(k['billed'], Decimal('50'))
        self.assertEqual(k['collected'], Decimal(0))
        self.assertEqual(k['occupancy'], 0)
        self.assertEqual(k['active_tenants'], 0)

    def test_empty_snapshot_has_safe_zero_values(self):
        result = summarize({k: [] for k in fixture()}, date(2026, 12, 2), date(2026, 12, 1))
        self.assertEqual(result['kpis']['occupancy'], 0)
        self.assertEqual(result['risk'], [])
        self.assertEqual(len(result['trend']), 6)

    def test_quarterly_and_yearly_boundaries(self):
        self.assertEqual(interval_start(date(2026, 12, 2), 'quarterly'), date(2026, 10, 1))
        self.assertEqual(interval_start(date(2026, 12, 2), 'yearly'), date(2026, 1, 1))
        result = self.calculate(grain='quarterly')
        self.assertEqual(result['period_end'], date(2027, 1, 1))
        self.assertEqual(result['kpis']['billed'], Decimal('370.10'))

    def test_snapshot_metrics_do_not_change_with_reporting_period(self):
        previous = summarize(fixture(), date(2026, 12, 2), date(2025, 1, 1))
        self.assertEqual(previous['kpis']['active_tenants'], 1)
        self.assertEqual(previous['kpis']['occupancy'], 50)
        self.assertEqual(previous['kpis']['billed'], 0)

    def test_aging_boundaries_and_paid_bills(self):
        data = fixture()
        data['fact_billing'] = [dict(data['fact_billing'][1], bill_key=str(i), balance=Decimal('1'),
            due_date=date.fromordinal(date(2026, 12, 2).toordinal()-days)) for i, days in enumerate([1, 30, 31, 60, 61, 90, 91])]
        result = summarize(data, date(2026, 12, 2), date(2026, 12, 1))
        self.assertEqual([r['value'] for r in result['aging']], [2, 2, 2, 1])


class ApiValidationTests(unittest.TestCase):
    def setUp(self):
        close_runtime()
        self.client = TestClient(app)

    def test_rejects_unknown_tables_and_sql_identifiers_before_connection(self):
        with patch('spartment.dashboard.app.database', side_effect=AssertionError('Must not connect')):
            self.assertEqual(self.client.get('/api/datasets/not_a_table/rows').status_code, 404)
            self.assertEqual(self.client.get('/api/datasets/fact_billing/rows', params={'sort': 'x; DROP TABLE y'}).status_code, 422)
            self.assertEqual(self.client.get('/api/datasets/fact_billing/rows', params={'direction': 'invalid'}).status_code, 422)

    def test_rejects_invalid_pagination_dates_and_grain(self):
        for path in ['/api/datasets/fact_billing/rows?page=0', '/api/datasets/fact_billing/rows?page_size=101',
                     '/api/datasets/fact_billing/rows?date_from=2026-12-02&date_to=2026-12-01',
                     '/api/dashboard?grain=weekly', '/api/dashboard?period=not-a-date']:
            self.assertEqual(self.client.get(path).status_code, 422, path)

    def test_missing_configuration_has_actionable_error(self):
        with patch('spartment.dashboard.app.load_env'), patch.dict(os.environ, {'SPARTMENT_DASHBOARD_DSN': '', 'SPARTMENT_LOAD_DSN': ''}):
            result = self.client.get('/api/snapshot')
            self.assertEqual(result.status_code, 503)
            self.assertIn('SPARTMENT_DASHBOARD_DSN', result.json()['detail'])

    def test_database_error_is_sanitized(self):
        import psycopg
        with patch('spartment.dashboard.app.load_env'), patch.dict(os.environ, {'SPARTMENT_DASHBOARD_DSN': 'private'}), \
                patch('spartment.dashboard.app.connections.connection', side_effect=psycopg.OperationalError('secret-password')):
            result = self.client.get('/api/snapshot')
            self.assertEqual(result.status_code, 503)
            self.assertNotIn('secret-password', result.text)


class PublicationCacheTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.cache = PublicationCache(clock=lambda: self.now)
        self.calls = 0

    def load(self, old, requested):
        self.calls += 1
        return {**old, 'snapshot': {'batch_id': 'one', 'completed_at': 1}, requested: [self.calls]}

    def test_repeat_filters_reuse_cache_until_expiry(self):
        first = self.cache.get('warehouse', 'data', self.load)
        self.now = 59
        self.assertIs(self.cache.get('warehouse', 'data', self.load), first)
        self.assertEqual(self.calls, 1)
        self.now = 60
        self.cache.get('warehouse', 'data', self.load)
        self.assertEqual(self.calls, 2)

    def test_force_check_and_namespace_changes_bypass_cache(self):
        self.cache.get('warehouse', 'data', self.load)
        self.cache.get('warehouse', 'data', self.load, force=True)
        self.cache.get('different-warehouse', 'data', self.load)
        self.assertEqual(self.calls, 3)

    def test_failures_are_retried_even_after_failed_forced_refresh(self):
        self.cache.get('warehouse', 'data', self.load)
        with self.assertRaises(RuntimeError):
            self.cache.get('warehouse', 'data', lambda *_: (_ for _ in ()).throw(RuntimeError('offline')), force=True)
        self.cache.get('warehouse', 'data', self.load)
        self.assertEqual(self.calls, 2)

    def test_concurrent_misses_load_only_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from time import sleep
        def load(old, requested):
            sleep(.02)
            return self.load(old, requested)
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: self.cache.get('warehouse', 'data', load), range(8)))
        self.assertEqual(self.calls, 1)
        self.assertTrue(all(result is results[0] for result in results))

    def test_new_batch_observation_invalidates_but_older_request_does_not(self):
        self.cache.get('warehouse', 'data', self.load)
        self.cache.observe('warehouse', {'batch_id': 'older', 'completed_at': 0})
        self.assertIn('data', self.cache.payload)
        self.cache.observe('warehouse', {'batch_id': 'newer', 'completed_at': 2})
        self.assertEqual(self.cache.payload, {})


@unittest.skipUnless(os.environ.get('SPARTMENT_TEST_DSN'), 'Use the disposable PostgreSQL runner')
class DashboardDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        close_runtime()
        # Reuse the existing exact Supabase schema fixture in a disposable database.
        from test_stage3_existing import ExistingWarehouseTests
        from spartment.stage3_load.pipeline import load
        cls.fixture_class = ExistingWarehouseTests
        cls.fixture_class.setUpClass()
        cls.fixture = ExistingWarehouseTests('runTest')
        try:
            cls.fixture.setUp()
            result = load(cls.fixture.settings, cls.fixture.path)
            if result['status'] != 'SUCCESS':
                raise AssertionError(result['status'])
            cls.env = patch.dict(os.environ, {'SPARTMENT_DASHBOARD_DSN': cls.fixture.dsn})
            cls.env.start()
            cls.client = TestClient(app)
        except BaseException:
            cls.fixture.doCleanups()
            cls.fixture_class.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        close_runtime()
        cls.env.stop()
        cls.fixture.doCleanups()
        cls.fixture_class.tearDownClass()

    def setUp(self):
        publications.clear()

    def test_all_datasets_and_details_match_counts(self):
        result = self.client.get('/api/datasets')
        self.assertEqual(result.status_code, 200, result.text)
        datasets = result.json()['datasets']
        self.assertEqual({d['id'] for d in datasets}, set(OUTPUT_TABLES))
        for d in datasets:
            r = self.client.get(f"/api/datasets/{d['id']}/rows").json()
            self.assertEqual(r['total'], d['count'])
            self.assertLessEqual(len(r['rows']), 25)
            if r['rows']:
                detail = self.client.get(f"/api/datasets/{d['id']}/rows/{r['rows'][0][d['key']]}")
                self.assertEqual(detail.status_code, 200, detail.text)
                self.assertEqual(detail.json()['row'], r['rows'][0])

    def test_read_only_and_repeatable_read_enforced(self):
        import psycopg
        with database() as conn:
            self.assertEqual(conn.execute('SHOW transaction_read_only').fetchone()['transaction_read_only'], 'on')
            self.assertEqual(conn.execute('SHOW transaction_isolation').fetchone()['transaction_isolation'], 'repeatable read')
            with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
                conn.execute('DELETE FROM warehouse.dim_date')

    def test_dashboard_reconciles_database_totals(self):
        meta = self.client.get('/api/snapshot').json()['snapshot']
        result = self.client.get('/api/dashboard', params={'period': meta['processing_period'][:4] + '-01-01', 'grain': 'yearly'})
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        with database() as conn:
            expected = conn.execute('SELECT coalesce(sum(total_amount),0) AS total FROM warehouse.fact_billing WHERE billing_period_date >= %s AND billing_period_date < %s', (data['period_start'], data['period_end'])).fetchone()['total']
            self.assertEqual(Decimal(data['kpis']['billed']), expected)

    def test_search_sort_pagination_and_safe_wildcards(self):
        first = self.client.get('/api/datasets/dim_date/rows', params={'page_size': 1, 'sort': 'date', 'direction': 'desc'}).json()
        second = self.client.get('/api/datasets/dim_date/rows', params={'page_size': 1, 'page': 2, 'sort': 'date', 'direction': 'desc'}).json()
        self.assertGreater(first['rows'][0]['date'], second['rows'][0]['date'])
        searched = self.client.get('/api/datasets/dim_date/rows', params={'q': first['rows'][0]['date']}).json()
        self.assertEqual(searched['total'], 1)
        literal = self.client.get('/api/datasets/dim_date/rows', params={'q': '%'}).json()
        self.assertEqual(literal['total'], 0)

    def test_filters_and_missing_records(self):
        meta = self.client.get('/api/snapshot').json()
        building = meta['buildings'][0]['building_key']
        for table in ('dim_room', 'fact_billing', 'fact_payment', 'fact_payment_correction'):
            r = self.client.get(f'/api/datasets/{table}/rows', params={'building': building})
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.get('/api/datasets/dim_date/rows', params={'building': building}).status_code, 422)
        self.assertEqual(self.client.get('/api/datasets/fact_billing/rows/not-found').status_code, 404)
        self.assertEqual(self.client.get('/api/dashboard?building=unknown').status_code, 422)

    def test_warm_dashboard_filters_need_no_database_reads(self):
        first = self.client.get('/api/dashboard')
        self.assertEqual(first.status_code, 200, first.text)
        with patch('spartment.dashboard.app.database', side_effect=AssertionError('Unexpected database read')):
            second = self.client.get('/api/dashboard?grain=quarterly')
            third = self.client.get('/api/dashboard?grain=yearly')
            self.assertEqual(second.status_code, 200)
            self.assertEqual(third.status_code, 200)
            self.assertEqual(first.json()['snapshot']['batch_id'], third.json()['snapshot']['batch_id'])

    def test_pool_reuses_connection_and_caps_connections(self):
        with database() as conn:
            first = conn.execute('SELECT pg_backend_pid() AS pid').fetchone()['pid']
        with database() as conn:
            second = conn.execute('SELECT pg_backend_pid() AS pid').fetchone()['pid']
        self.assertEqual(first, second)
        self.assertEqual(connections.pool.max_size, 4)

    def test_refresh_and_rows_detect_replaced_snapshot(self):
        from spartment.stage3_load.pipeline import load
        for suffix, detect in [('refresh-cache', 'refresh'), ('rows-cache', 'rows')]:
            before = self.client.get('/api/dashboard').json()['snapshot']['batch_id']
            result = load(self.fixture.settings, self.fixture.batch(suffix))
            self.assertEqual(result['status'], 'SUCCESS', result['status'])
            self.assertEqual(self.client.get('/api/snapshot').json()['snapshot']['batch_id'], before)
            route = '/api/snapshot?refresh=true' if detect == 'refresh' else '/api/datasets/fact_billing/rows'
            observed = self.client.get(route)
            self.assertEqual(observed.status_code, 200, observed.text)
            self.assertEqual(observed.json()['snapshot']['batch_id'], result['batch_id'])
            after = self.client.get('/api/dashboard')
            self.assertEqual(after.status_code, 200, after.text)
            self.assertEqual(after.json()['snapshot']['batch_id'], result['batch_id'])


if __name__ == '__main__':
    unittest.main()
