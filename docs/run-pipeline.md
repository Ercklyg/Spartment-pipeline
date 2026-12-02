# Run extraction, transformation, and load

Copy these commands into **Windows PowerShell**. Run them from the repository root. The commands use the project virtual environment directly, so activating it is optional.

Use either the full-pipeline command in section 2 or the individual stages in section 3. A normal Load replaces the published analytical snapshot after validation; a Load dry run stages and validates the input, then rolls back.

## 1. Prepare the environment

```powershell
Set-Location 'C:\Users\labol\Spartment-pipeline'
```

For a new checkout, create the virtual environment and install the project with its Load dependencies. Skip this block if the environment is already installed.

```powershell
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
.\.venv\Scripts\python.exe -m pip install -e '.[load]'
if ($LASTEXITCODE -ne 0) { throw 'Project installation failed.' }
```

Create `.env` only if it does not already exist:

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
```

Edit `.env` locally using [.env.example](../.env.example) as the reference:

| Setting | Purpose |
| --- | --- |
| `SUPABASE_URL` | Source operational project's API URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Source operational project's service-role key |
| `SPARTMENT_LOAD_DSN` | Destination warehouse's restricted PostgreSQL runtime connection |
| `SPARTMENT_LOAD_OWNER_DSN` | Destination owner connection for provisioning and pre-refresh backups |
| `SPARTMENT_PG_BIN` | PostgreSQL client tools directory, for example `C:/Program Files/PostgreSQL/18/bin` |
| `SPARTMENT_LOAD_CAPACITY_EVIDENCE` | Optional path to fresh destination disk-headroom evidence |

Keep real credentials in `.env`, which is ignored by Git. Source API credentials and destination database credentials serve different projects and purposes. Use the destination direct/session connection on port 5432 with TLS.

The runtime role is already provisioned in this workspace. Check its saved connection and the reviewed target schema without publishing data:

```powershell
.\.venv\Scripts\python.exe -m spartment.stage3_load.cli inspect
if ($LASTEXITCODE -ne 0) { throw 'Destination inspection failed; resolve configuration/schema errors first.' }
```

For a genuinely new destination login, follow [Load setup](load.md#101-supabase-configuration). Provisioning and schema migrations are separate owner operations; they are not part of every ETL run.

## 2. Run all three stages with one command

First check that the required environment settings are present:

```powershell
.\.venv\Scripts\python.exe -m spartment.stage3_load.daily --check-only
if ($LASTEXITCODE -ne 0) { throw 'Required environment settings are missing.' }
```

`--check-only` checks setting presence. It does not test source access, destination connectivity, approval, or storage capacity.

Run extraction, transformation, and publication in dependency order:

```powershell
.\.venv\Scripts\python.exe -m spartment.stage3_load.daily
if ($LASTEXITCODE -ne 0) { throw 'Pipeline stopped; inspect the stage logs before rerunning.' }
```

This command uses the current Asia/Manila processing date, stops when an upstream stage does not approve its output, and gives Load a 30-minute execution window with bounded transient retries. It does not register or enable a schedule. Avoid running it concurrently with the individual commands below or an active scheduler.

Load may hold for missing/stale capacity evidence or another non-critical warning. A previous batch's review is not approval for a new batch. See section 5 for handling a held Load.

## 3. Run each stage separately

Use this route when you want to inspect each handover and perform a Load dry run before publication. Run the steps in order in the same PowerShell session. Replace the example IDs with the actual IDs printed by your commands.

### Stage 1: Extraction

```powershell
.\.venv\Scripts\python.exe -m spartment.stage1_extract.cli
if ($LASTEXITCODE -ne 0) { throw 'Extraction was not APPROVED; stop before transformation.' }
```

Find the new handover if needed:

```powershell
Get-ChildItem -LiteralPath 'rawdata/_handover' -Filter '*.json' |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 5 Name, LastWriteTime
```

Set the exact extraction run ID, without the `.json` suffix, and inspect its approval:

```powershell
$extractionRunId = 'REPLACE_WITH_EXTRACTION_RUN_ID'
$extractionHandover = Get-Content -LiteralPath "rawdata/_handover/$extractionRunId.json" -Raw | ConvertFrom-Json
if ($extractionHandover.acceptance_decision.decision -ne 'APPROVED') {
    throw 'The selected extraction handover is not APPROVED.'
}
```

### Stage 2: Transformation

Pass that exact extraction run to Stage 2:

```powershell
.\.venv\Scripts\python.exe -m spartment.stage2_transform.cli --parent-run-id $extractionRunId
if ($LASTEXITCODE -ne 0) { throw 'Transformation did not complete successfully; inspect its validation report.' }
```

Stage 2 prints its transformation run ID and handover path. Select that exact run, without the `.json` suffix:

```powershell
$transformationRunId = 'REPLACE_WITH_TRANSFORMATION_RUN_ID'
$loadHandoverPath = "transformed/_handover/$transformationRunId.json"
$transformationHandover = Get-Content -LiteralPath $loadHandoverPath -Raw | ConvertFrom-Json
if ($transformationHandover.parent_run_id -ne $extractionRunId) {
    throw 'The selected transformation belongs to a different extraction run.'
}
if ($transformationHandover.acceptance_decision.decision -ne 'APPROVED' -or
    $transformationHandover.released_for_load -ne $true) {
    throw 'Load requires an APPROVED and released transformation handover.'
}
```

Stage 2's `--allow-manual-review` option does not override Stage 3's APPROVED-only input requirement. Resolve upstream defects or review the applicable transformation policy before continuing.

### Stage 3: Load dry run

```powershell
.\.venv\Scripts\python.exe -m spartment.stage3_load.cli run --handover $loadHandoverPath --dry-run
if ($LASTEXITCODE -ne 0) { throw 'Load dry run failed; inspect its checks before publishing.' }
```

Expect `status=DRY_RUN` and `published=false`. Read the resulting Load summary for warnings as well as failures: a dry run can exit successfully with warnings that will hold normal publication. It does not replace the warehouse snapshot.

### Stage 3: Publish

When the exact package and its checks are ready, publish it:

```powershell
.\.venv\Scripts\python.exe -m spartment.stage3_load.cli run --handover $loadHandoverPath
if ($LASTEXITCODE -ne 0) { throw 'Load did not finish successfully; inspect its status and checks.' }
```

Expected outcomes:

- `SUCCESS`, `APPROVED`, `published=true`: the new snapshot committed.
- `SKIPPED_ALREADY_LOADED`, `published=false`: this exact batch was already committed; no additional analytical writes occurred.
- `HELD`, `MANUAL REVIEW`: a warning needs review; no new snapshot was published.
- `FAILED`, `REJECTED`: validation/execution failed; review the error code and rollback evidence.
- `COMMIT_UNKNOWN`: determine commit state using reconciliation before replaying.

## 4. Find outputs and verify completion

| Stage | Artifacts |
| --- | --- |
| Extraction | `rawdata/<table>/<run_date>/<table>.csv`, `rawdata/_handover/<extraction_run_id>.json`, `rawdata/_validation/<extraction_run_id>.json` |
| Transformation | `transformed/<table>/<run_date>/<table>_<run_date>.csv`, `transformed/_handover/<transformation_run_id>.json`, `transformed/_validation/<transformation_run_id>.json` |
| Load | `logs/spartment-load/<run_date>/<load_run_id>.json`, associated table logs, `loaded/_handover/<load_run_id>.json` |
| Successful Load exports | `loaded/exports/<load_run_id>/`: 13 CSVs and `manifest.json` |
| Pre-refresh backup | `backups/spartment-warehouse/<load_run_id>.dump` and checksum manifest, when replacing a registered snapshot |
| Full-pipeline runner | `logs/spartment-daily/<run_date>/<daily_run_id>.json` |

Inspect a specific Load completion using the run ID printed by Stage 3:

```powershell
$loadRunId = 'REPLACE_WITH_LOAD_RUN_ID'
$completion = Get-Content -LiteralPath "loaded/_handover/$loadRunId.json" -Raw | ConvertFrom-Json
$completion | Select-Object run_id, batch_id, status, acceptance_decision, published, pre_load_result, post_load_result, export_status, export_path
$completion.checks | Format-Table check_id, severity, result -AutoSize
```

For a new publication, confirm `SUCCESS`, `published=true`, passing critical checks, and reconciled table counts. Check `export_status` separately: an export failure after commit does not undo database publication and the CLI can still exit 0. The completion identifies retained frozen inputs for export recovery.

## 5. Holds, reruns, and recovery

For a critical failure, correct the reported problem and rerun the appropriate stage. Keep run IDs and handovers intact; do not edit approval fields to force publication.

For a non-critical Load hold, supply fresh evidence or have the maintainer record a review for the exact batch/checksums using the [Load review procedure](load.md#102-load-and-recovery). If that review file exists:

```powershell
$reviewFile = 'loaded/_reviews/REPLACE_WITH_REVIEW_FILE.json'
.\.venv\Scripts\python.exe -m spartment.stage3_load.cli run --handover $loadHandoverPath --review-file $reviewFile
if ($LASTEXITCODE -ne 0) { throw 'Reviewed Load did not complete successfully.' }
```

To resolve an interrupted or unknown attempt from its database registry evidence:

```powershell
.\.venv\Scripts\python.exe -m spartment.stage3_load.cli reconcile --run-id $loadRunId
if ($LASTEXITCODE -ne 0) { throw 'Reconciliation failed; inspect recovery evidence before replaying.' }
```

Reconciliation resolves attempt evidence without loading the data again. Replaying an identical committed package normally produces `SKIPPED_ALREADY_LOADED`.

| Stage | Exit codes |
| --- | --- |
| Extraction | `0` approved; `1` extraction failure; `2` configuration; `3` schema unreachable; `4` rejected; `5` manual review |
| Transformation | `0` approved or explicitly released manual review; `1` failure/rejection; `2` configuration; `3` input/schema error; `5` manual review held |
| Load | `0` success/no-op/dry run; `1` failed execution; `2` configuration; `5` held; `6` unknown commit |

## 6. Run the regression suite

```powershell
.\.venv\Scripts\python.exe tools/test_stage3.py --pg-bin 'C:/Program Files/PostgreSQL/18/bin'
if ($LASTEXITCODE -ne 0) { throw 'Regression tests failed.' }
```

Adjust the PostgreSQL directory to the installed version. This runner starts a disposable local database and removes it afterward; it does not use the live Supabase warehouse.

For detailed stage specifications, see [extraction](extraction.md), [transformation](transformation.md), and [loading](load.md).
