# Spartment Analytics

A local, read-only web app for the published destination Supabase warehouse. The sidebar opens **Dashboard** and **Loaded Data**. It does not run the ETL pipeline or edit database records.

## Install and start

Run once from the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dashboard]"
npm --prefix dashboard ci
npm --prefix dashboard run build
```

Start the app:

```powershell
.\.venv\Scripts\spartment-dashboard.exe
```

Open **http://127.0.0.1:8000**. The server binds only to localhost. Stop with Ctrl+C. Rebuild the frontend and restart the server after frontend changes.

The backend reads the root `.env` through the existing configuration loader. Set `SPARTMENT_DASHBOARD_DSN` to a destination database connection, or leave it empty to use `SPARTMENT_LOAD_DSN`. A dedicated role with SELECT access on `warehouse` and `warehouse_meta` is suitable. No provisioning or schema changes are performed. Owner credentials and source API keys are never used by the dashboard.

Database reads use a pool of at most four connections, with read-only, repeatable-read transactions and a 15-second statement timeout. Idle connections are released after five minutes, and the pool closes when the server stops. Database credentials stay on the server; responses contain sanitized connection errors and do not contain the batch's raw internal report.

## Dashboard calculations

- **Total billed:** sum of `fact_billing.total_amount` for the selected billing periods.
- **Payments collected:** sum of `fact_payment.amount` by payment date in the selected reporting period. A payment can settle a bill from another month.
- **Outstanding balance:** sum of selected-period billing balances.
- **Overdue balance:** selected-period positive balances with due dates strictly before the loaded reference date. Fully paid bills are excluded regardless of stored overdue flags.
- **Room occupancy:** occupied rooms divided by all rooms in the current loaded snapshot. Reserved and maintenance rooms remain in the denominator.
- **Active tenants:** distinct tenants on active loaded leases. These two snapshot KPIs follow building selection but do not change with the reporting period.

The default month is the latest published processing month. Quarterly and yearly selectors expand it to its containing calendar quarter/year. The trend covers six intervals ending at the selected interval. The interface uses PHP currency and Asia/Manila dates. Amounts travel over the API as decimal strings; aggregation uses Python Decimal. JavaScript converts chart and display values to numbers only for presentation.

The compact **Data as of** label shows the snapshot reference date from the published batch report, with the processing period as a fallback. Refresh retrieves new publications. This warehouse replaces analytical rows on each load, so historical room occupancy and old snapshots are not invented from the preserved batch registry.

## Loading speed and freshness

The server caches the six dashboard datasets, building options, and dataset counts for the published batch. Dashboard queries select only the columns needed for the calculations and use PostgreSQL pipeline mode. The catalog's 13 counts use a single combined query. Changing the reporting period or building reuses the cached datasets and preserves Decimal-based calculations.

The server checks the publication at most once per 60 seconds while its required cache sections are present. A missing section is loaded in a fresh transaction and checks publication as part of that read. **Refresh data** always checks the actual current batch immediately, waits for that check, then reloads the active view. If the batch is unchanged, the server can reuse its immutable datasets. A new batch replaces the cached sections together; failed reads are retried rather than cached.

The browser keeps up to 50 successful responses in memory, shares concurrent requests, and reuses visited pages and filters. Responses are revalidated against a shared 60-second publication-check deadline. Previously loaded content remains visible during updates. Refresh and observed batch changes invalidate browser responses, including requests that were still in flight. Caches disappear when the app or browser page is restarted; they do not use local storage.

Table rows and record details are still read from the database on server requests, with their batch resolved in the same transaction. They invalidate the server publication cache if they observe a newer batch. The browser may reuse a previously fetched table page within the freshness window. An idle page does not poll continuously; interacting with it after the freshness window or pressing Refresh triggers checking.

Read-only benchmark:

```powershell
.\.venv\Scripts\python.exe tools/benchmark_dashboard.py
```

Measured on December 2, 2026, using the same local environment and destination warehouse. Values below are individual API request timings, not full browser page timings; network conditions vary.

| Request | Before | After |
| --- | ---: | ---: |
| First metadata request | 3.957 s | 3.180 s |
| First dashboard request after metadata | 6.279 s | 1.720 s |
| Repeated dashboard request | 6.556 s | 0.004 s |
| Change to quarterly reporting | 6.575 s | 0.004 s |
| Dataset catalog | 7.462 s | 1.153 s |
| Billing table page | 4.199 s | 1.149 s |

The optimized benchmark opened one database connection across nine requests. Its forced Refresh took 0.861 seconds; the following dashboard request took 0.004 seconds because the published batch was unchanged. The first visit still includes a remote connection and dataset download.

## Loaded Data

The dataset selector exposes all 13 analytical tables, friendly labels, and current row counts. Search is literal and case insensitive across stored fields. Sort columns and datasets are allowlisted. Pagination defaults to 25 rows, with 50 and 100 options. Use Columns to expose technical fields; open a record for every stored field, including lineage.

Date filters use inclusive **From** and exclusive **Before** dates in Asia/Manila. The filtered date column is labeled. Building filters appear only for tables with a building/room/bill/payment relationship. Status options come from the transformation contract. Dashboard follow-up links preserve the selected billing period, building, overdue condition, and tenant when applicable. Pagination resets when a new batch is observed.

## Development and verification

Run the backend as above and start Vite in another terminal:

```powershell
npm --prefix dashboard run dev
```

Vite prints its local address and proxies `/api` to port 8000. OpenAPI documentation is at `/api/docs`.

```powershell
# Calculation and HTTP validation tests, without a database connection:
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_dashboard.py -v

# All dashboard tests, using a disposable local PostgreSQL database:
.\.venv\Scripts\python.exe tools/test_stage3.py --pg-bin 'C:/Program Files/PostgreSQL/18/bin' --pattern test_dashboard.py

# Independent read-only reconciliation against the configured destination:
.\.venv\Scripts\python.exe tools/verify_dashboard.py

# Browser response-cache and request-ordering tests (Node.js 22.18+):
npm --prefix dashboard test
```

The live verification prints aggregate totals and identifiers, not tenant records. The disposable tests use the existing exact Supabase schema fixture and never modify the real warehouse. Missing configuration, unavailable databases, empty datasets, zero denominators, and invalid filters have explicit UI or API states.

### Verified on December 2, 2026

- Production frontend build and TypeScript checks passed.
- All 25 dashboard tests passed against disposable PostgreSQL, with no skips; all nine browser-cache tests passed.
- All 13 live dataset counts and row endpoints matched the published batch `spartment-transform-2026-12-02-1328-b1`, containing 2,519 rows.
- Independent SQL confirmed 2026 billed amounts of PHP 567,896.00, collected payments of PHP 409,614.00, outstanding balances of PHP 158,282.00, and overdue balances of PHP 90,782.00. These are yearly totals; the default December view uses December only.
- Chrome checks confirmed desktop and phone layouts, sidebar navigation, loaded records, and the record drawer. The phone viewport was 393px wide.
- After optimization, Chrome checks confirmed immediate cached page revisits, reporting-filter updates, and forced Refresh without blanking existing metrics.
- Verification made zero warehouse writes.

The frontend uses system font fallbacks if Google Fonts is unavailable. It supports keyboard navigation, a modal record drawer, mobile navigation, horizontal table scrolling, and reduced-motion preferences. This release has no authentication and is intended for local use only; do not expose the server to a shared network without adding access controls.
