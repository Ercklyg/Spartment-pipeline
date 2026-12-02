# Spartment Pipeline

Operational and analytical batch data pipeline for the Spartment apartment management system.

Stage 1 extracts the operational tables from the source Supabase app project into `rawdata/`, validates them, and records an acceptance decision. Stage 2 transforms one validated Stage 1 batch into the analytical model under `transformed/`. Stage 3 validates an approved transformation handover and publishes all 13 tables into the existing Supabase warehouse in one transaction, preserving its `warehouse_meta` batch history.

## Documentation

- [Analytics dashboard](docs/dashboard.md) - local property KPIs, charts, and an explorer for all 13 loaded datasets
- [Run the pipeline](docs/run-pipeline.md) - copyable PowerShell commands for setup, all three stages, verification, and recovery
- [Stage 1: Data Extraction](docs/extraction.md) - extraction specification, data contract, and operations runbook
- [Stage 2: Data Transformation](docs/transformation.md) - transformation specification and output contract
- [Stage 3: Data Load](docs/load.md) - Supabase destination setup, existing contract, validation, retention, and recovery
- [Load verification](docs/load-verification.md) - integration evidence and deployment limits
- [Pipeline verification: 2026-12-02](docs/pipeline-verification-2026-12-02.md) - fresh extraction, transformation, verified publication, backup/export checks, and regression results
- [Supabase compatibility](docs/supabase-compatibility.md) - observed existing schema and non-destructive adapter behavior

## Layout

```
config/extraction.toml        non secret settings
dags/                         Airflow DAGs
src/spartment/
  common/                     config, models, JSON writers, retention
  stage1_extract/             contract, source, guard, extract, validate, handover, cli
  stage2_transform/           cleaning, dimensions, facts, validation, handover, cli
  stage3_load/                schema, package checks, COPY, reconciliation, backup, recovery
migrations/                   SQL migrations for the source database
docs/                         stage specifications
rawdata/                      staged output, not version controlled
transformed/                  transformed output, not version controlled
logs/                         run logs, not version controlled
quarantine/                   rejected records, not version controlled
```

Stages are independent packages. Stage 2 reads `rawdata/` and imports `spartment.common.models`; it never imports Stage 1 internals and never connects to Supabase.

Stage 3 consumes Stage 2's public output contract and approved CSV handover. It never connects to the operational Supabase source. It requires the optional PostgreSQL driver: `pip install -e ".[load]"`.

## Setup

Use Python 3.11 or later. Stage 3 also needs PostgreSQL client tools (`pg_dump` and `pg_restore`) for pre-refresh backups. For Windows virtual-environment commands, follow [Run the pipeline](docs/run-pipeline.md#1-prepare-the-environment).

```bash
python -m pip install -e ".[load]"
test -f .env || cp .env.example .env
```

The Bash commands above preserve an existing `.env`. Configure `.env` using the placeholders in `.env.example`: Stage 1 needs `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`; Stage 3 needs `SPARTMENT_LOAD_DSN`, the owner connection for setup/backups, and `SPARTMENT_PG_BIN` when client tools are not on PATH. The file lives at the repository root and is excluded from version control. Keep source API credentials and destination database credentials distinct. Follow [Load setup](docs/load.md#101-supabase-configuration) when provisioning a new restricted runtime role.

If the console scripts are not on your PATH, use the module form:

```bash
python -m spartment.stage1_extract.cli
python -m spartment.stage2_transform.cli
python -m spartment.stage3_load.cli inspect
python -m spartment.stage3_load.cli run --handover PATH --dry-run
python -m spartment.stage2_transform.retention
python -m spartment.common.retention
```

## Commands

```bash
spartment-extract                        # extract, validate, gate
spartment-extract --tables rooms,bills   # subset of tables
spartment-extract --strict-contract      # reject on any schema drift
spartment-extract --no-extra-columns     # contract columns only
spartment-extract --skip-validation      # debugging only

spartment-transform                      # transform the current Stage 1 batch
spartment-transform --parent-run-id ID   # transform a specific Stage 1 run
spartment-transform --allow-manual-review  # release a held MANUAL REVIEW batch
spartment-transform --dry-run            # validate without writing files

spartment-load inspect --owner          # read-only existing Supabase schema/count check
spartment-load provision-existing --role spartment_activity_loader  # new role only; refuses to reset an existing role
spartment-load inspect                  # verify saved restricted runtime connection
spartment-load run --handover PATH --dry-run  # stage and check, roll back
spartment-load run --handover PATH       # publish one exact approved handover
spartment-load reconcile --run-id ID     # resolve interrupted/unknown commit evidence
spartment-load-retain                    # operational-log retention preview
spartment-load-retain --apply            # archive table logs after 90 days

spartment-retain                         # Stage 1 retention dry run, nothing removed
spartment-retain --apply                 # perform Stage 1 deletions

spartment-transform-retain               # Stage 2 retention dry run, nothing removed
spartment-transform-retain --apply       # archive/prune expired Stage 2 logs
spartment-transform-retain --apply --include-quarantine  # also remove expired quarantine
```

Stage 2 per-table logs expire after `retention.operational_days` (default 90)
and are gzip-compressed into `logs/spartment-transformation/_archive/` when
`--apply` is used. Run summaries expire after `retention.audit_days`
(default 365) and are archived on the same schedule. Rejected-record
quarantine files also expire after the audit window, but their removal is
opt-in via `--include-quarantine`. Deletion/archival writes an audit record
under `logs/spartment-transformation/_retention/`.

### Exit codes

Stage 1:

| Code | Meaning |
| --- | --- |
| 0 | `APPROVED` |
| 1 | Extraction failure |
| 2 | Configuration or argument error |
| 3 | Schema unreachable |
| 4 | `REJECTED` |
| 5 | `MANUAL REVIEW` |

Stage 2:

| Code | Meaning |
| --- | --- |
| 0 | `APPROVED`, or released `MANUAL REVIEW` |
| 1 | Rejected or transformation failure |
| 2 | Configuration or argument error |
| 3 | Unusable parent, input error, or schema drift |
| 5 | `MANUAL REVIEW` held |

Stage 3:

| Code | Meaning |
| --- | --- |
| 0 | Success, already-loaded no-op, dry run, or inspection; check `export_status` separately |
| 1 | Failed execution |
| 2 | Configuration or argument error |
| 5 | Load warning held for review |
| 6 | Unknown commit; reconcile before replaying |

## Output

Stage 1:

```
rawdata/<table>/<run_date>/<table>.csv   staged dataset
rawdata/_metadata/<run_id>.json          per table run record
rawdata/_validation/<run_id>.json        validation checks
rawdata/_handover/<run_id>.json          acceptance decision and handover package
```

Stage 2:

```
transformed/<table>/<run_date>/<table>_<run_date>.csv  transformed dataset
transformed/_validation/<run_id>.json                  validation checks and decision
transformed/_handover/<run_id>.json                    transformed handover package
logs/spartment-transformation/<run_date>/<run_id>_<table>.json  per table run log
logs/spartment-transformation/<run_date>/<run_id>.json          run summary
quarantine/transformation/<run_date>/<table>_rejected.csv       rejected records
```

Stage 3:

```
logs/spartment-load/<run_date>/<load_run_id>.json                 run summary
logs/spartment-load/<run_date>/<load_run_id>_<table>.json         individual table log
loaded/_handover/<load_run_id>.json                              completion record
loaded/exports/<load_run_id>/<table>.csv                         successful-load export
loaded/exports/<load_run_id>/manifest.json                       export counts and checksums
backups/spartment-warehouse/<load_run_id>.dump                    pre-refresh backup
```

Run IDs are `spartment-extract-<date>-<HHMM>` and `spartment-transform-<date>-<HHMM>`, with a counter suffix if the same minute is reused, so run logs are not overwritten. Load IDs are `spartment-load-<date>-<HHMMSS>-<random_suffix>`. Transformed datasets are intentionally idempotent by `run_date`; Load freezes and verifies the exact approved input before staging. Exports are created only after a new successful publication, and backups are required when replacing a registered snapshot.

## Schedule

The schedules below are configured in code. They have not been activated or verified as scheduled executions in this workspace; manual pipeline execution is documented in the [dated verification](docs/pipeline-verification-2026-12-02.md).

The optional Airflow DAG `spartment_daily_extraction` is configured for 01:00 Asia/Manila daily with 3 retries and exponential backoff. Tasks: `extract_and_validate` -> `acceptance_gate` -> `retain`. Credentials come from the Airflow connection `spartment_postgres`.

The optional Airflow DAG `spartment_daily_transformation` is configured for 02:00 Asia/Manila daily. Tasks: `transform_and_validate` -> `acceptance_gate` -> `retain`. Only transformation read/parse failures retry (3 retries, 5-minute exponential backoff); schema/data defects fail immediately. The acceptance gate runs after a successful transformation, resolves the parent Stage 1 run from the DAG logical date, holds promotion when the decision is `MANUAL REVIEW`, and fails the DAG for rejected batches. The retention task runs regardless of upstream failure.

Stage 3's optional Airflow DAG `spartment_daily_load` runs at 03:00 Asia/Manila and waits for approved transformation evidence for the logical date. It enforces approval again before publication; a Stage 2 manual-release flag cannot bypass the Load approval gate.

For a free Windows setup, `python -m spartment.stage3_load.daily` runs all three stages sequentially and stops on upstream rejection or warning. `tools/register_daily_task.ps1` creates a disabled daily 01:00 Task Scheduler task for review. Choose Windows scheduling or Airflow; the laptop must be awake during execution. See [Load setup and verification](docs/load.md#10-commands-verification-and-activity-completion) for environment variables, testing, and activation requirements.
