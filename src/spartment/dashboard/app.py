"""Local HTTP application. No warehouse writes or pipeline execution."""
from contextlib import contextmanager, asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
import os
from uuid import UUID

import psycopg
from psycopg import sql
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from spartment.common.config import load_env, REPO_ROOT
from spartment.stage2_transform.contract import OUTPUT_COLUMNS, OUTPUT_TABLES, OUTPUT_TYPES, CODE_DOMAINS
from .analytics import summarize
from .runtime import connections, publications, close_runtime

@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        close_runtime()


app = FastAPI(title='Spartment Analytics', docs_url='/api/docs', redoc_url=None, lifespan=lifespan)
LABELS = dict(zip(OUTPUT_TABLES, ['Calendar', 'Buildings', 'Rooms', 'Tenants', 'Leases', 'Assignments',
    'Billing', 'Payments', 'Payment corrections', 'Inquiries', 'Tenant requests', 'Occupancy events', 'Notifications']))
KEYS = {t: OUTPUT_COLUMNS[t][0] for t in OUTPUT_TABLES}


def clean(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def response(value):
    return JSONResponse(clean(value), headers={'Cache-Control': 'no-store'})


def destination_dsn():
    load_env()
    dsn = os.getenv('SPARTMENT_DASHBOARD_DSN') or os.getenv('SPARTMENT_LOAD_DSN')
    if not dsn:
        raise HTTPException(503, 'Set SPARTMENT_DASHBOARD_DSN or SPARTMENT_LOAD_DSN in the repository .env file.')
    return dsn


@contextmanager
def database(dsn=None):
    try:
        with connections.connection(dsn or destination_dsn()) as conn:
            yield conn
    except psycopg.Error:
        raise HTTPException(503, 'The warehouse could not be read. Check the destination connection and database permissions.') from None


def snapshot(conn):
    row = conn.execute('''SELECT b.batch_id, b.processing_period, b.snapshot_end, b.completed_at,
        b.run_id, b.transformation_run_id, b.report->>'reference_date' AS reference_date
        FROM warehouse_meta.current_batch c JOIN warehouse_meta.batches b USING(batch_id)''').fetchone()
    if not row:
        raise HTTPException(404, 'No published warehouse snapshot is available yet.')
    row['reference_date'] = date.fromisoformat(row['reference_date']) if row['reference_date'] else row['processing_period']
    return row


def table_name(name):
    if name not in OUTPUT_TABLES:
        raise HTTPException(404, 'Unknown dataset.')
    return sql.Identifier('warehouse', name)


DASHBOARD_TABLES = ('dim_room', 'dim_building', 'dim_tenant', 'dim_lease', 'fact_billing', 'fact_payment')
DASHBOARD_COLUMNS = {
    'dim_room': ('room_key', 'building_key', 'status', 'is_occupied'),
    'dim_building': ('building_key', 'name'),
    'dim_tenant': ('tenant_key', 'full_name'),
    'dim_lease': ('room_key', 'tenant_key', 'is_active'),
    'fact_billing': ('bill_key', 'room_key', 'tenant_key', 'billing_period_date', 'due_date', 'total_amount', 'balance'),
    'fact_payment': ('bill_key', 'payment_date', 'amount'),
}


def dataset_catalog(conn, meta):
    counts_query = sql.SQL(' UNION ALL ').join(
        sql.SQL('SELECT {} AS table_name, count(*) AS count FROM {} WHERE load_batch_id = %s').format(
            sql.Literal(table), table_name(table)) for table in OUTPUT_TABLES)
    counts = {row['table_name']: row['count'] for row in conn.execute(counts_query, [meta['batch_id']] * len(OUTPUT_TABLES)).fetchall()}
    items = []
    for table in OUTPUT_TABLES:
        columns = [*OUTPUT_COLUMNS[table], 'load_batch_id']
        items.append({'id': table, 'name': LABELS[table], 'count': counts[table], 'key': KEYS[table],
                      'statuses': sorted(CODE_DOMAINS.get(table, {}).get('status', [])),
                      'columns': [{'id': c, 'label': c.replace('_', ' ').capitalize(), 'type': OUTPUT_TYPES[table].get(c, 'text')} for c in columns],
                      'building_filter': any(c in columns for c in ('building_key', 'room_key', 'bill_key', 'payment_key')),
                      'date_column': next((c for c in ('billing_period_date', 'payment_date', 'created_at', 'move_in_date', 'move_in', 'date') if c in columns), None)})
    return items


def publication(section='buildings', force=False):
    dsn = destination_dsn()

    def load(previous, requested):
        with database(dsn) as conn:
            meta = snapshot(conn)
            candidate = dict(previous) if previous.get('snapshot', {}).get('batch_id') == meta['batch_id'] else {}
            candidate['snapshot'] = meta
            if requested == 'data' and 'data' not in candidate:
                with conn.pipeline():
                    cursors = {table: conn.execute(sql.SQL('SELECT {} FROM {} WHERE load_batch_id = %s').format(
                                                  sql.SQL(', ').join(map(sql.Identifier, DASHBOARD_COLUMNS[table])), table_name(table)),
                                                  (meta['batch_id'],)) for table in DASHBOARD_TABLES}
                candidate['data'] = {table: cursor.fetchall() for table, cursor in cursors.items()}
                candidate['buildings'] = sorted(
                    [{'building_key': b['building_key'], 'name': b['name']} for b in candidate['data']['dim_building']],
                    key=lambda b: b['name'])
            if 'buildings' not in candidate:
                candidate['buildings'] = conn.execute('SELECT building_key, name FROM warehouse.dim_building WHERE load_batch_id = %s ORDER BY name',
                                                     (meta['batch_id'],)).fetchall()
            if requested == 'datasets' and 'datasets' not in candidate:
                candidate['datasets'] = dataset_catalog(conn, meta)
        return candidate

    return publications.get(dsn, section, load, force)


@app.get('/api/snapshot')
def metadata(refresh: bool = False):
    cached = publication(force=refresh)
    return response({'snapshot': cached['snapshot'], 'buildings': cached['buildings']})


@app.get('/api/dashboard')
def dashboard(period: date | None = None, grain: str = Query('monthly', pattern='^(monthly|quarterly|yearly)$'), building: str | None = None):
    cached = publication('data')
    meta, data = cached['snapshot'], cached['data']
    if building and building not in {b['building_key'] for b in data['dim_building']}:
        raise HTTPException(422, 'Unknown building.')
    return response({'snapshot': meta, **summarize(data, meta['reference_date'], period or meta['processing_period'], grain, building)})


@app.get('/api/datasets')
def datasets():
    cached = publication('datasets')
    return response({'snapshot': cached['snapshot'], 'datasets': cached['datasets']})


def conditions(table, batch, q='', status=None, building=None, date_from=None, date_to=None, tenant=None, overdue=False, reference=None):
    columns = [*OUTPUT_COLUMNS[table], 'load_batch_id']
    clauses, args = [sql.SQL('t.load_batch_id = %s')], [batch]
    if q:
        # Cast only allowlisted columns and treat wildcard characters literally.
        clauses.append(sql.SQL('(') + sql.SQL(' OR ').join(sql.SQL('t.{}::text ILIKE %s').format(sql.Identifier(c)) for c in columns) + sql.SQL(')'))
        escaped = q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        args.extend([f'%{escaped}%'] * len(columns))
    if status and 'status' in columns:
        clauses.append(sql.SQL('t.status = %s')); args.append(status)
    if tenant and 'tenant_key' in columns:
        clauses.append(sql.SQL('t.tenant_key = %s')); args.append(tenant)
    if building:
        if 'building_key' in columns:
            clauses.append(sql.SQL('t.building_key = %s'))
        elif 'room_key' in columns:
            clauses.append(sql.SQL('t.room_key IN (SELECT room_key FROM warehouse.dim_room WHERE building_key = %s)'))
        elif 'bill_key' in columns:
            clauses.append(sql.SQL('t.bill_key IN (SELECT b.bill_key FROM warehouse.fact_billing b JOIN warehouse.dim_room r USING(room_key) WHERE r.building_key = %s)'))
        elif 'payment_key' in columns:
            clauses.append(sql.SQL('t.payment_key IN (SELECT p.payment_key FROM warehouse.fact_payment p JOIN warehouse.fact_billing b USING(bill_key) JOIN warehouse.dim_room r USING(room_key) WHERE r.building_key = %s)'))
        else:
            raise HTTPException(422, 'This dataset does not support building filters.')
        args.append(building)
    date_column = next((c for c in ('billing_period_date', 'payment_date', 'created_at', 'move_in_date', 'move_in', 'date') if c in columns), None)
    for value, operator in ((date_from, '>='), (date_to, '<')):
        if value and date_column:
            clauses.append(sql.SQL('t.{} {} %s').format(sql.Identifier(date_column), sql.SQL(operator)))
            args.append(value)
    if overdue and table == 'fact_billing':
        clauses.append(sql.SQL('t.balance > 0 AND t.due_date < %s')); args.append(reference)
    return sql.SQL(' AND ').join(clauses), args


@app.get('/api/datasets/{table}/rows')
def rows(table: str, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
         q: str = Query('', max_length=200), sort: str | None = None, direction: str = Query('asc', pattern='^(asc|desc)$'),
         status: str | None = None, building: str | None = None, date_from: date | None = None,
         date_to: date | None = None, tenant: str | None = None, overdue: bool = False):
    name = table_name(table)
    sort = sort or KEYS[table]
    if sort not in (*OUTPUT_COLUMNS[table], 'load_batch_id'):
        raise HTTPException(422, 'Unknown sort column.')
    if date_from and date_to and date_from >= date_to:
        raise HTTPException(422, 'The end date must follow the start date.')
    dsn = destination_dsn()
    with database(dsn) as conn:
        meta = snapshot(conn)
        where, args = conditions(table, meta['batch_id'], q, status, building, date_from, date_to, tenant, overdue, meta['reference_date'])
        with conn.pipeline():
            count_cursor = conn.execute(sql.SQL('SELECT count(*) AS count FROM {} t WHERE {}').format(name, where), args)
            rows_cursor = conn.execute(sql.SQL('SELECT t.* FROM {} t WHERE {} ORDER BY {} {} NULLS LAST, {} ASC LIMIT %s OFFSET %s').format(
                name, where, sql.Identifier(sort), sql.SQL(direction), sql.Identifier(KEYS[table])), [*args, page_size, (page-1)*page_size])
        count, records = count_cursor.fetchone()['count'], rows_cursor.fetchall()
    publications.observe(dsn, meta)
    return response({'snapshot': meta, 'rows': records, 'total': count, 'page': page, 'page_size': page_size})


@app.get('/api/datasets/{table}/rows/{key}')
def detail(table: str, key: str):
    name = table_name(table)
    dsn = destination_dsn()
    with database(dsn) as conn:
        meta = snapshot(conn)
        record = conn.execute(sql.SQL('SELECT * FROM {} WHERE {} = %s AND load_batch_id = %s').format(name, sql.Identifier(KEYS[table])), (key, meta['batch_id'])).fetchone()
    publications.observe(dsn, meta)
    if record is None:
        raise HTTPException(404, 'Record not found in the current snapshot.')
    return response({'snapshot': meta, 'row': record})


DIST = REPO_ROOT / 'dashboard' / 'dist'
if (DIST / 'assets').is_dir():
    app.mount('/assets', StaticFiles(directory=DIST / 'assets'), name='assets')


@app.get('/{path:path}')
def frontend(path: str):
    if path.startswith('api/'):
        raise HTTPException(404, 'Unknown API route.')
    if not (DIST / 'index.html').is_file():
        raise HTTPException(503, 'Build the frontend first: cd dashboard; npm install; npm run build')
    return FileResponse(DIST / 'index.html')


def main():
    import uvicorn
    uvicorn.run('spartment.dashboard.app:app', host='127.0.0.1', port=8000)
