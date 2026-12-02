import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BarChart, Bar, CartesianGrid, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from 'recharts';
import { Building2, LayoutDashboard, Database, Menu, X, RefreshCw, CalendarDays, ChevronDown, ChevronLeft, ChevronRight, Search, SlidersHorizontal, Wallet, CircleDollarSign, CreditCard, TriangleAlert, Users, DoorOpen, ArrowUpDown, Layers, ShieldCheck, Clock3, ChartNoAxesCombined, PanelLeftClose, Info } from 'lucide-react';
import './styles.css';
import { defaultColumns } from './columns';
import { apiClient } from './api';

type Row = Record<string, any>;
type Column = { id: string; label: string; type: string };
type Dataset = { statuses: string[]; id: string; name: string; count: number; key: string; columns: Column[]; building_filter: boolean; date_column: string | null };
type Meta = { batch_id: string; processing_period: string; snapshot_end: string; completed_at: string; reference_date: string; run_id: string };
type LinkFilters = { tenant?: string; overdue?: string; date_from?: string; date_to?: string; building?: string };
const money = (v: any) => new Intl.NumberFormat('en-PH', { style: 'currency', currency: 'PHP', maximumFractionDigits: 2 }).format(Number(v || 0));
const compact = (v: any) => new Intl.NumberFormat('en-PH', { notation: 'compact', maximumFractionDigits: 1 }).format(Number(v || 0));
const dateTime = (v: string) => new Date(v).toLocaleString('en-PH', { timeZone: 'Asia/Manila', month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
const palette = ['#2563eb', '#0d9488', '#f59e0b', '#94a3b8', '#cbd5e1'];
const api = (path: string, signal?: AbortSignal) => apiClient.request(path, signal);
function useApi(path: string, revision: number) {
  const [state, set] = useState<{ data: any; error: string; loading: boolean }>(() => { const data = apiClient.peek(path); return { data: data ?? null, error: '', loading: data === undefined }; });
  useEffect(() => {
    const controller = new AbortController();
    const cached = apiClient.peek(path);
    set(s => ({ data: cached ?? s.data, loading: cached === undefined, error: '' }));
    api(path, controller.signal).then(data => { if (!controller.signal.aborted) set({ data, error: '', loading: false }); }).catch(e => {
      if (!controller.signal.aborted && e.name !== 'AbortError') set(s => ({ data: s.data, error: e.message, loading: false }));
    });
    return () => controller.abort();
  }, [path, revision]);
  return state;
}
function query(values: Row) { return new URLSearchParams(Object.entries(values).filter(([, v]) => v !== '' && v !== undefined).map(([k, v]) => [k, String(v)])).toString(); }
function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return <div className="error-state" role="alert"><TriangleAlert size={28}/><h3>Unable to read warehouse data</h3><p>{message}</p><button className="button primary" onClick={retry}><RefreshCw size={16}/>Try again</button></div>;
}
function Empty({ text = 'No records match this selection.' }: { text?: string }) { return <div className="empty"><Database size={27}/><strong>Nothing here yet</strong><span>{text}</span></div>; }
function Skeleton() { return <div className="skeleton-grid" aria-label="Loading warehouse data" role="status">{Array.from({ length: 6 }, (_, i) => <div className="skeleton" key={i}/>)}<div className="skeleton wide"/></div>; }
function App() {
  const [page, setPage] = useState(location.pathname.startsWith('/data') ? 'data' : 'dashboard');
  const [mobile, setMobile] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [revision, setRevision] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState('');
  const [building, setBuilding] = useState('');
  const [linkFilters, setLinkFilters] = useState<LinkFilters>({});
  const [selectedDataset, setSelectedDataset] = useState('fact_billing');
  const metadata = useApi('snapshot', revision);
  const meta: Meta | undefined = metadata.data?.snapshot;
  const refresh = async () => {
    if (refreshing) return;
    setRefreshing(true); setRefreshError('');
    try { await apiClient.refresh(); setRevision(v => v + 1); }
    catch (e) { setRefreshError(e instanceof Error ? e.message : 'Could not refresh warehouse data.'); }
    finally { setRefreshing(false); }
  };
  useEffect(() => {
    const update = () => setRevision(v => v + 1);
    window.addEventListener('warehouse-batch-changed', update);
    return () => window.removeEventListener('warehouse-batch-changed', update);
  }, []);
  useEffect(() => {
    const handler = () => setPage(location.pathname.startsWith('/data') ? 'data' : 'dashboard');
    window.addEventListener('popstate', handler); return () => window.removeEventListener('popstate', handler);
  }, []);
  const navigate = (next: string) => { setPage(next); history.pushState({}, '', next === 'data' ? '/data' : '/'); setMobile(false); };
  const openBilling = (filters: LinkFilters) => { setSelectedDataset('fact_billing'); setLinkFilters(filters); navigate('data'); };
  return <div className={`app ${collapsed ? 'collapsed' : ''}`}>
    {mobile && <button className="scrim" aria-label="Close navigation" onClick={() => setMobile(false)}/>}
    <aside className={`sidebar ${mobile ? 'open' : ''}`}>
      <a className="brand" aria-label="Spartment dashboard" href="/" onClick={e => { e.preventDefault(); navigate('dashboard'); }}><span className="brand-icon"><Building2 size={26}/></span><span className="brand-copy"><strong>Spartment<span className="brand-dot">.</span></strong><small>PROPERTY INTELLIGENCE</small></span></a>
      <nav aria-label="Main navigation"><button title="Dashboard" className={page === 'dashboard' ? 'active' : ''} onClick={() => navigate('dashboard')}><LayoutDashboard size={20}/><span>Dashboard</span>{page === 'dashboard' && <i/>}</button><button title="Loaded Data" className={page === 'data' ? 'active' : ''} onClick={() => { setLinkFilters({}); navigate('data'); }}><Database size={20}/><span>Loaded Data</span>{page === 'data' && <i/>}</button></nav>
      <div className="sidebar-bottom"><button className="collapse-button" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={() => setCollapsed(v => !v)}><PanelLeftClose size={18}/><span>Collapse sidebar</span></button></div>
    </aside>
    <div className="main-shell"><header className="topbar"><div className="breadcrumb"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMobile(true)}><Menu size={21}/></button><strong>{page === 'dashboard' ? 'Dashboard' : 'Loaded Data'}</strong></div></header>
      <main><div className="page-heading"><h1>{page === 'dashboard' ? 'Dashboard' : 'Loaded Data'}</h1><button className={`button refresh ${metadata.loading || refreshing ? 'is-loading' : ''}`} disabled={refreshing} onClick={refresh}><RefreshCw size={16}/>Refresh data</button></div>
      {refreshError && <p className="refresh-error" role="alert">{refreshError} Use Refresh data to retry.</p>}
      {metadata.error ? <ErrorState message={metadata.error} retry={refresh}/> : !meta ? <Skeleton/> : <>
        {page === 'dashboard' ? <Dashboard revision={revision} meta={meta} buildings={metadata.data.buildings} building={building} setBuilding={setBuilding} retry={refresh} openBilling={openBilling}/> : <DataExplorer key={JSON.stringify(linkFilters)} revision={revision} retry={refresh} buildings={metadata.data.buildings} initialDataset={selectedDataset} linkFilters={linkFilters}/>}
      </>}</main></div>
  </div>;
}
function Dashboard({ revision, meta, buildings, building, setBuilding, retry, openBilling }: { revision: number; meta: Meta; buildings: Row[]; building: string; setBuilding: (v: string) => void; retry: () => void; openBilling: (v: LinkFilters) => void }) {
  const [period, setPeriod] = useState(meta.processing_period.slice(0, 7));
  const [grain, setGrain] = useState('monthly');
  const state = useApi('dashboard?' + query({ period: period + '-01', grain, building }), revision);
  const data = state.data;
  const filters = { date_from: data?.period_start, date_to: data?.period_end, building };
  const latest: Meta = data?.snapshot || meta;
  const k = data?.kpis;
  const periodLabel = period ? new Date(period + '-01T00:00:00').toLocaleDateString('en-PH', { month: 'long', year: 'numeric' }) : '';
  const metrics = k ? [
    { name: 'Total billed', value: money(k.billed), caption: 'By billing period', icon: Wallet, tone: 'blue' },
    { name: 'Payments collected', value: money(k.collected), caption: 'By payment date', icon: CircleDollarSign, tone: 'teal' },
    { name: 'Outstanding balance', value: money(k.outstanding), caption: 'Unpaid selected-period bills', icon: CreditCard, tone: 'violet' },
    { name: 'Overdue balance', value: money(k.overdue), caption: 'Past due at snapshot date', icon: TriangleAlert, tone: 'amber' },
    { name: 'Room occupancy', value: Number(k.occupancy).toFixed(1) + '%', caption: `Across ${k.rooms} rooms · snapshot`, icon: DoorOpen, tone: 'blue' },
    { name: 'Active tenants', value: k.active_tenants, caption: 'Distinct tenants · active leases', icon: Users, tone: 'teal' },
  ] : [];
  return <><div className="filter-toolbar"><div className="segmented" aria-label="Reporting interval">{['monthly', 'quarterly', 'yearly'].map(v => <button key={v} aria-pressed={grain === v} onClick={() => setGrain(v)} className={grain === v ? 'selected' : ''}>{v[0].toUpperCase() + v.slice(1)}</button>)}</div><div className="toolbar-right"><label className="select-field building-select"><Building2 size={16}/><select aria-label="Building" value={building} onChange={e => setBuilding(e.target.value)}><option value="">All buildings</option>{buildings.map(b => <option key={b.building_key} value={b.building_key}>{b.name}</option>)}</select><ChevronDown size={14}/></label><label className="select-field month-field"><CalendarDays size={16}/><input type="month" aria-label="Reporting month" value={period} onChange={e => { if (e.target.value) setPeriod(e.target.value); }}/></label></div></div>
    <div className="snapshot-line">{state.loading && data && <span role="status" className="updating">Updating?</span>}Data as of <strong>{latest.reference_date}</strong></div>
    {state.error ? <ErrorState message={state.error} retry={retry}/> : state.loading && !data ? <Skeleton/> : <>
    <section className="kpi-grid" aria-label="Key performance indicators">{metrics.map(({ name, value, caption, icon: Icon, tone }) => <article className="kpi-card" key={name}><div className="kpi-top"><span>{name}</span><span className={`metric-icon ${tone}`}><Icon size={19}/></span></div><strong className="kpi-value">{value}</strong><small>{caption}</small></article>)}</section>
    <div className="charts-grid"><section className="card trend-card"><div className="card-heading"><div><h2><span className="heading-icon blue"><ChartNoAxesCombined size={18}/></span>Billing & collections</h2><p>Six {grain === 'monthly' ? 'months' : grain === 'quarterly' ? 'quarters' : 'years'} through {periodLabel}</p></div><div className="legend"><span><i style={{ background: '#bcd3ff' }}/>Billed</span><span><i style={{ background: '#2563eb' }}/>Collected</span></div></div><div className="chart trend-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.trend} barGap={5} margin={{ top: 14, right: 5, left: 2, bottom: 0 }}><defs><linearGradient id="barBlue" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#6197ff"/><stop offset="100%" stopColor="#2563eb"/></linearGradient></defs><CartesianGrid strokeDasharray="3 4" vertical={false} stroke="#e7edf5"/><XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: '#718096', fontSize: 12 }} dy={9}/><YAxis axisLine={false} tickLine={false} tickFormatter={v => '₱' + compact(v)} tick={{ fill: '#718096', fontSize: 12 }} width={58}/><Tooltip cursor={{ fill: '#f1f5ff' }} formatter={(v, name) => [money(v), name === 'billed' ? 'Billed' : 'Collected']} contentStyle={{ borderRadius: 12, border: '1px solid #e2e8f0', fontSize: 13 }}/><Bar dataKey="billed" fill="#bcd3ff" radius={[5, 5, 0, 0]} maxBarSize={33}/><Bar dataKey="collected" fill="url(#barBlue)" radius={[5, 5, 0, 0]} maxBarSize={33}/></BarChart></ResponsiveContainer></div><div className="card-footnote"><Info size={13}/>Billed by billing period; collected by payment date. Amounts in PHP.</div></section>
    <section className="card occupancy-card"><div className="card-heading"><div><h2><span className="heading-icon teal"><Building2 size={18}/></span>Room occupancy</h2></div><span className="pill neutral">{k.rooms} rooms</span></div>{k.rooms ? <><div className="donut-wrap"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={data.occupancy} dataKey="value" innerRadius={69} outerRadius={91} paddingAngle={3} stroke="none" startAngle={90} endAngle={-270}>{data.occupancy.map((r: Row, i: number) => <Cell key={r.name} fill={palette[i]}/>)}</Pie><Tooltip/></PieChart></ResponsiveContainer><div className="donut-center"><strong>{Number(k.occupancy).toFixed(1)}<small>%</small></strong><span>occupied</span></div></div><div className="occupancy-legend">{data.occupancy.map((r: Row, i: number) => <div key={r.name}><span><i style={{ background: palette[i] }}/>{r.name}</span><strong>{r.value}</strong></div>)}</div></> : <Empty text="No rooms are available for this building."/>}</section>
    <section className="card aging-card"><div className="card-heading"><div><h2><span className="heading-icon amber"><Clock3 size={18}/></span>Overdue balance aging</h2><p>Selected-period bills · as of {latest.reference_date}</p></div></div><div className="aging-total">{money(k.overdue)}<span>total past due</span></div><div className="aging-bars">{data.aging.map((r: Row, i: number) => <div className="aging-row" key={r.name}><div><span>{r.name}</span><strong>{money(r.value)}</strong></div><div className="progress-track"><span style={{ width: `${Number(k.overdue) ? Number(r.value) / Number(k.overdue) * 100 : 0}%`, background: ['#fbbf24', '#f59e0b', '#f97316', '#ef4444'][i] }}/></div></div>)}</div></section>
    <section className="card buildings-card"><div className="card-heading"><div><h2><span className="heading-icon blue"><Building2 size={18}/></span>Occupancy by building</h2></div></div><div className="building-bars">{data.buildings.length ? data.buildings.map((b: Row) => <div className="building-row" key={b.name}><div><strong>{b.name}</strong><span>{b.occupied} / {b.rooms} rooms <b>{Number(b.rate).toFixed(0)}%</b></span></div><div className="progress-track"><span style={{ width: `${b.rate}%` }}/></div></div>) : <Empty/>}</div></section>
    <section className="card risk-card"><div className="card-heading"><div><h2><span className="heading-icon rose"><TriangleAlert size={18}/></span>Tenants to follow up</h2><p>Highest overdue balances for the selected period</p></div><button className="text-button" onClick={() => openBilling({ ...filters, overdue: 'true' })}>View billing</button></div>{data.risk.length ? <div className="risk-table"><table><thead><tr><th>Tenant</th><th>Overdue bills</th><th className="align-right">Balance</th></tr></thead><tbody>{data.risk.map((r: Row) => <tr key={r.tenant_key}><td><button className="tenant-link" onClick={() => openBilling({ ...filters, tenant: r.tenant_key, overdue: 'true' })}><span className="tenant-avatar">{r.name[0]}</span>{r.name}</button></td><td><span className="pill amber">{r.bills} {r.bills === 1 ? 'bill' : 'bills'}</span></td><td className="align-right risk-amount">{money(r.balance)}</td></tr>)}</tbody></table></div> : <Empty text="No overdue balances for this selection."/>}</section>
    </div></>}
  </>;
}

function CellValue({ value, column }: { value: any; column?: Column }) {
  if (value === null || value === undefined || value === '') return <span className="null-value">—</span>;
  if (typeof value === 'boolean') return <span className={`boolean ${value ? 'yes' : ''}`}>{value ? 'Yes' : 'No'}</span>;
  if (column?.id === 'status') return <span className={`pill ${['PAID', 'ACTIVE', 'RESOLVED', 'OCCUPIED'].includes(value) ? 'teal' : ['PENDING', 'PARTIAL', 'NEW', 'RESERVED'].includes(value) ? 'amber' : 'neutral'}`}>{String(value).replaceAll('_', ' ')}</span>;
  if (column?.type === 'money') return <span className="tabular">{money(value)}</span>;
  if (column?.type === 'timestamp') return <span>{dateTime(value)}</span>;
  return <span>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</span>;
}
function DataExplorer({ revision, retry, buildings, initialDataset, linkFilters }: { revision: number; retry: () => void; buildings: Row[]; initialDataset: string; linkFilters: LinkFilters }) {
  const catalog = useApi('datasets', revision);
  const [datasetId, setDatasetId] = useState(initialDataset);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  const [search, setSearch] = useState('');
  const [debounced, setDebounced] = useState('');
  const [sort, setSort] = useState('');
  const [direction, setDirection] = useState('asc');
  const [status, setStatus] = useState('');
  const [building, setBuilding] = useState(linkFilters.building || '');
  const [from, setFrom] = useState(linkFilters.date_from || '');
  const [to, setTo] = useState(linkFilters.date_to || '');
  const [tenant, setTenant] = useState(linkFilters.tenant || '');
  const [overdue, setOverdue] = useState(linkFilters.overdue || '');
  const [hidden, setHidden] = useState<string[]>([]);
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [selectedRow, setSelectedRow] = useState<string | null>(null);
  const [detailRow, setDetailRow] = useState<any>(null);
  const [detailError, setDetailError] = useState('');
  const dialogRef = useRef<HTMLDialogElement>(null);
  const columnMenuRef = useRef<HTMLDivElement>(null);
  const batch = useRef('');
  const datasets: Dataset[] = catalog.data?.datasets || [];
  const dataset = datasets.find(d => d.id === datasetId);
  useEffect(() => { const timer = setTimeout(() => { setDebounced(search); setPage(1); }, 300); return () => clearTimeout(timer); }, [search]);
  useEffect(() => { const handler = (e: MouseEvent) => { if (!columnMenuRef.current?.contains(e.target as Node)) setColumnsOpen(false); }; document.addEventListener('mousedown', handler); return () => document.removeEventListener('mousedown', handler); }, []);
  const params = query({ page, page_size: size, q: debounced, sort, direction, status, building, date_from: from, date_to: to, tenant, overdue });
  const records = useApi(`datasets/${datasetId}/rows?${params}`, revision);
  useEffect(() => {
    const next = records.data?.snapshot.batch_id;
    if (next && batch.current && next !== batch.current) setPage(1);
    if (next) batch.current = next;
  }, [records.data?.snapshot.batch_id]);
  useEffect(() => {
    setSelectedRow(null); setDetailRow(null); dialogRef.current?.close();
  }, [datasetId, records.data?.snapshot.batch_id]);
  useEffect(() => {
    if (!selectedRow) return;
    const controller = new AbortController();
    setDetailRow(null); setDetailError('');
    api(`datasets/${datasetId}/rows/${encodeURIComponent(selectedRow)}`, controller.signal).then(setDetailRow).catch(e => { if (e.name !== 'AbortError') setDetailError(e.message); });
    return () => controller.abort();
  }, [selectedRow, datasetId, revision]);
  const changeDataset = (id: string) => { setDatasetId(id); setPage(1); setSearch(''); setDebounced(''); setSort(''); setStatus(''); setBuilding(''); setFrom(''); setTo(''); setTenant(''); setOverdue(''); setHidden([]); };
  const clearFilters = () => { setSearch(''); setDebounced(''); setStatus(''); setBuilding(''); setFrom(''); setTo(''); setTenant(''); setOverdue(''); setPage(1); };
  const defaultHidden = (c: Column) => !(defaultColumns[datasetId] || []).includes(c.id);
  const visible = dataset?.columns.filter(c => !hidden.includes(c.id) && (!defaultHidden(c) || hidden.includes('show:' + c.id))) || [];
  const count = records.data?.total || 0;
  const pages = Math.max(1, Math.ceil(count / size));
  const hasFilters = !!(search || status || building || from || to || tenant || overdue);
  const currentMeta: Meta | undefined = records.data?.snapshot || catalog.data?.snapshot;
  return <>
    <div className="data-summary"><div><span className="summary-icon blue"><Database size={22}/></span><div><small>Published datasets</small><strong>{datasets.length || '—'}<span> analytical tables</span></strong></div></div><div><span className="summary-icon teal"><Layers size={22}/></span><div><small>Total loaded rows</small><strong>{datasets.length ? datasets.reduce((s, d) => s + d.count, 0).toLocaleString() : '—'}<span> in this snapshot</span></strong></div></div><div><span className="summary-icon violet"><CalendarDays size={22}/></span><div><small>Snapshot reference date</small><strong>{currentMeta?.reference_date || '—'}</strong></div></div></div>
    <section className="card data-card"><div className="data-card-top"><div><h2>Warehouse explorer</h2></div><span className="pill blue"><ShieldCheck size={13}/>Read-only</span></div>
    <div className="dataset-selector"><label><span>DATASET</span><div className="select-field"><Database size={17}/><select aria-label="Dataset" value={datasetId} onChange={e => changeDataset(e.target.value)}>{datasets.length ? datasets.map(d => <option key={d.id} value={d.id}>{d.name} · {d.count.toLocaleString()} rows</option>) : <option>Loading datasets…</option>}</select><ChevronDown size={14}/></div></label><div className="dataset-description"><strong>{dataset?.name || 'Loading…'}</strong><code>warehouse.{datasetId}</code></div></div>
    <div className="table-toolbar"><label className="search-field"><Search size={17}/><input aria-label="Search loaded records" placeholder="Search this dataset…" value={search} onChange={e => setSearch(e.target.value)}/>{search && <button className="icon-button" aria-label="Clear search" onClick={() => setSearch('')}><X size={14}/></button>}</label><div className="table-filter-actions">{dataset?.columns.some(c => c.id === 'status') && <label className="select-field"><select aria-label="Status filter" value={status} onChange={e => { setStatus(e.target.value); setPage(1); }}><option value="">All statuses</option>{(dataset?.statuses || []).map(s => <option key={s}>{s}</option>)}</select><ChevronDown size={14}/></label>}{dataset?.building_filter && <label className="select-field"><select aria-label="Data building filter" value={building} onChange={e => { setBuilding(e.target.value); setPage(1); }}><option value="">All buildings</option>{buildings.map(b => <option key={b.building_key} value={b.building_key}>{b.name}</option>)}</select><ChevronDown size={14}/></label>}<div className="column-menu-container" ref={columnMenuRef}><button className="button" aria-expanded={columnsOpen} onClick={() => setColumnsOpen(v => !v)}><SlidersHorizontal size={15}/>Columns</button>{columnsOpen && <div className="column-menu"><strong>Visible columns</strong>{dataset?.columns.map(c => <label key={c.id}><input type="checkbox" disabled={visible.length === 1 && visible[0].id === c.id} checked={visible.some(v => v.id === c.id)} onChange={e => { setHidden(h => e.target.checked ? [...h.filter(k => k !== c.id), 'show:' + c.id] : [...h.filter(k => k !== 'show:' + c.id), c.id]); }}/>{c.label}</label>)}</div>}</div></div></div>
    {dataset?.date_column && <div className="date-filters"><span><CalendarDays size={14}/>{dataset.date_column.replaceAll('_', ' ')}</span><label>From<input type="date" value={from} onChange={e => { setFrom(e.target.value); setPage(1); }}/></label><label>Before<input type="date" value={to} onChange={e => { setTo(e.target.value); setPage(1); }}/></label>{overdue && <span className="pill amber">Overdue only</span>}{tenant && <span className="pill blue">Selected tenant</span>}{hasFilters && <button className="text-button" onClick={clearFilters}>Clear filters</button>}</div>}
    {catalog.error || records.error ? <ErrorState message={catalog.error || records.error} retry={retry}/> : <><div className="table-meta" role="status"><span><strong>{count.toLocaleString()}</strong> matching records {records.loading && <span className="loading-label">· Loading…</span>}</span><span>Click a row to see all fields</span></div><div className={`table-scroll ${records.loading ? 'table-loading' : ''}`}><table className="records-table"><thead><tr>{visible.map(c => <th key={c.id} aria-sort={sort === c.id ? (direction === 'asc' ? 'ascending' : 'descending') : 'none'}><button onClick={() => { setSort(c.id); setDirection(sort === c.id && direction === 'asc' ? 'desc' : 'asc'); setPage(1); }}>{c.label}<ArrowUpDown size={12}/></button></th>)}<th><span className="sr-only">Record details</span></th></tr></thead><tbody>{records.data?.rows.map((r: Row) => <tr key={r[dataset?.key || '']} onClick={() => { setSelectedRow(String(r[dataset!.key])); dialogRef.current?.showModal(); }}>{visible.map((c, i) => <td key={c.id} title={typeof r[c.id] === 'string' ? r[c.id] : undefined}>{i === 0 ? <button className="row-open" onClick={e => { e.stopPropagation(); setSelectedRow(String(r[dataset!.key])); dialogRef.current?.showModal(); }}><CellValue value={r[c.id]} column={c}/></button> : <CellValue value={r[c.id]} column={c}/>}</td>)}<td><button className="icon-button" aria-label="View record details"><ChevronRight size={16}/></button></td></tr>)}</tbody></table>{!records.loading && !count && <Empty/>}{records.loading && !records.data && <Skeleton/>}</div><div className="pagination"><span>{count ? (page-1)*size+1 : 0}–{Math.min(page*size, count)} of {count.toLocaleString()} records</span><div><label>Rows per page<select aria-label="Rows per page" value={size} onChange={e => { setSize(Number(e.target.value)); setPage(1); }}>{[25, 50, 100].map(n => <option key={n}>{n}</option>)}</select></label><span>Page {page} of {pages}</span><button className="icon-button" aria-label="Previous page" disabled={page <= 1 || records.loading} onClick={() => setPage(p => p-1)}><ChevronLeft size={18}/></button><button className="icon-button" aria-label="Next page" disabled={page >= pages || records.loading} onClick={() => setPage(p => p+1)}><ChevronRight size={18}/></button></div></div></>}
    </section>
    <dialog className="detail-drawer" ref={dialogRef} aria-labelledby="detail-title" onClose={() => setSelectedRow(null)} onClick={e => { if (e.target === dialogRef.current) dialogRef.current?.close(); }}><div className="drawer-content"><div className="drawer-header"><div><span className="eyebrow">RECORD DETAILS</span><h2 id="detail-title">{dataset?.name}</h2></div><button className="icon-button" aria-label="Close record details" onClick={() => dialogRef.current?.close()}><X size={20}/></button></div><p className="drawer-description">All stored fields, including original identifiers and load lineage.</p>{detailError ? <ErrorState message={detailError} retry={retry}/> : detailRow ? <><dl className="detail-fields">{Object.entries(detailRow.row).map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd><CellValue value={value} column={dataset?.columns.find(c => c.id === key)}/></dd></div>)}</dl><div className="drawer-batch"><Layers size={16}/><span>Batch {detailRow.snapshot.batch_id}</span></div></> : <Skeleton/>}</div></dialog>
  </>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
