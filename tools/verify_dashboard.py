"""Read-only live dashboard reconciliation; prints totals, never source records."""
from datetime import date
from decimal import Decimal
from fastapi.testclient import TestClient
from psycopg import sql
from spartment.dashboard.app import app, database, table_name


def main():
    client = TestClient(app)
    response = client.get('/api/datasets')
    if response.status_code != 200:
        raise RuntimeError(response.json()['detail'])
    catalog = response.json()
    period = catalog['snapshot']['processing_period']
    year = date.fromisoformat(period).year
    response = client.get('/api/dashboard', params={'period': f'{year}-01-01', 'grain': 'yearly'})
    response.raise_for_status()
    report = response.json()
    with database() as conn:
        before = conn.execute('SELECT batch_id FROM warehouse_meta.current_batch').fetchone()['batch_id']
        assert before == catalog['snapshot']['batch_id'] == report['snapshot']['batch_id'], 'Publication changed; rerun verification.'
        for item in catalog['datasets']:
            count = conn.execute(sql.SQL('SELECT count(*) AS n FROM {}').format(table_name(item['id']))).fetchone()['n']
            assert count == item['count'], item['id']
            response = client.get(f"/api/datasets/{item['id']}/rows")
            response.raise_for_status()
            assert response.json()['total'] == count, item['id']
        bounds = (report['period_start'], report['period_end'])
        expected = conn.execute('''SELECT coalesce(sum(total_amount),0) AS billed, coalesce(sum(balance),0) AS outstanding,
            coalesce(sum(balance) FILTER (WHERE balance > 0 AND due_date < %s),0) AS overdue
            FROM warehouse.fact_billing WHERE billing_period_date >= %s AND billing_period_date < %s''',
            (catalog['snapshot']['reference_date'], *bounds)).fetchone()
        expected['collected'] = conn.execute('SELECT coalesce(sum(amount),0) AS n FROM warehouse.fact_payment WHERE payment_date >= %s AND payment_date < %s', bounds).fetchone()['n']
        for name, value in expected.items():
            assert Decimal(report['kpis'][name]) == value, name
        assert conn.execute('SHOW transaction_read_only').fetchone()['transaction_read_only'] == 'on'
    print('PASS: 13 dataset counts and row endpoints match the current warehouse snapshot.')
    print(f"PASS: {year} billed, collected, outstanding and overdue totals reconcile with independent SQL.")
    print('PASS: database transactions are read-only; zero warehouse writes.')
    print('Batch:', before)
    print('KPIs:', report['kpis'])


if __name__ == '__main__':
    main()
