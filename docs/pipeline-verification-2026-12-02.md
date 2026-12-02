# Pipeline verification: 2026-12-02

Times and processing dates use Asia/Manila. This record contains run identifiers, counts, and validation results, without source rows or credentials.

## Execution and lineage

| Step | Run ID | Result |
| --- | --- | --- |
| Extraction | `spartment-extract-2026-12-02-1327` | SUCCESS / PASS / APPROVED; 1,329 rows across 12 source tables |
| Transformation | `spartment-transform-2026-12-02-1328` | APPROVED and released; 2,519 analytical rows across 13 tables |
| Initial Load dry run | `spartment-load-2026-12-02-133037-045ab4d1` | FAILED before staging because the saved destination connection was rejected |
| Repeated Load dry run | `spartment-load-2026-12-02-133628-0bb572ca` | DRY_RUN; 2,519 rows staged, all rolled back; no publication |
| Publication | `spartment-load-2026-12-02-134411-2a4e040e` | SUCCESS / APPROVED / published=true; 2,519 rows committed and 13 CSVs exported |

Batch: `spartment-transform-2026-12-02-1328-b1`. The transformation references the exact extraction above. Its processing period and reference date are `2026-12-02`; its source snapshot window is `2026-12-02T13:27:41.068027+08:00` through `2026-12-02T13:27:49.378282+08:00`.

The initial destination rejection was `(ENOTFOUND) tenant/user ... not found`. The user corrected the local connection settings. A subsequent restricted-runtime inspection passed connection and strict schema validation against the existing Supabase warehouse, with zero warehouse writes. The approved extraction and transformation did not need to be repeated.

## Counts and dry-run reconciliation

| Table | Received | Staged | Rolled back | Committed by dry run |
| --- | ---: | ---: | ---: | ---: |
| dim_date | 1,190 | 1,190 | 1,190 | 0 |
| dim_building | 4 | 4 | 4 | 0 |
| dim_room | 33 | 33 | 33 | 0 |
| dim_tenant | 34 | 34 | 34 | 0 |
| dim_lease | 31 | 31 | 31 | 0 |
| fact_assignment | 31 | 31 | 31 | 0 |
| fact_billing | 308 | 308 | 308 | 0 |
| fact_payment | 257 | 257 | 257 | 0 |
| fact_payment_correction | 3 | 3 | 3 | 0 |
| fact_inquiry | 2 | 2 | 2 | 0 |
| fact_tenant_request | 2 | 2 | 2 | 0 |
| fact_occupancy_event | 4 | 4 | 4 | 0 |
| fact_notification | 620 | 620 | 620 | 0 |
| **Total** | **2,519** | **2,519** | **2,519** | **0** |

All critical pre-load checks passed: approved package/lineage/checksums/counts, connection, permissions, schema, duplicate identity, freshness/locking, typed staging/relationships, and capacity reserve. Dry-run duration was 73,843 ms. Post-publication reconciliation and commit confirmation were not exercised by this dry run.

PRE-08 measured database usage at 17,192,627 bytes, a reserve of 29,418,496 bytes, and a configured database budget of 450,000,000 bytes. Local free space was 24,061,865,984 bytes against 110,619,440 bytes required.

PRE-12 warned because no fresh project-bound physical disk-headroom evidence was available and the local free-space ratio was below the configured 20% warning threshold. The warning required an exact-batch review before publication. No previous batch's warning approval was reused.

The inspected prior publication contained 2,515 rows. The dry run left it in place and generated no successful-load CSV export. The subsequent approved publication replaced it as described below.

## Successful publication and independent verification

The user supplied a fresh dashboard screenshot showing 14% disk usage: database 29 MB, WAL 80 MB, and system 167.1 MB. It did not provide an exact available-disk-byte measurement; no such measurement was invented. The user explicitly approved accepting PRE-12 for this exact 2,519-row batch and publishing with a backup. The approval, reviewer/time/reason, and exact checksum map were recorded in `loaded/_reviews/spartment-transform-2026-12-02-1328-PRE-12.json`. This is not standing approval for future batches. All critical validations remained mandatory.

Load `spartment-load-2026-12-02-134411-2a4e040e` completed SUCCESS / APPROVED / published=true in 183,032 ms. It replaced batch `spartment-transform-2026-11-24-2310-b1`. The loader recorded 51 checks: all critical checks passed, PRE-12 remained visible with its accepted review, and the overall post-load result was PASS. Each table's committed count equals its Received count in the table above, for a total of 2,519 rows and zero Load rejects.

Before replacement, the loader downloaded a custom-format backup to `backups/spartment-warehouse/spartment-load-2026-12-02-134411-2a4e040e.dump`, with its checksum/readability manifest. Its archive readability check passed. The new publication produced 13 analytical CSVs and `manifest.json` under `loaded/exports/spartment-load-2026-12-02-134411-2a4e040e/`.

An independent verification used a read-only repeatable-read database transaction and local artifact checks. It confirmed:

- The current-batch pointer and registry identify this exact batch and load run, with the expected input checksums.
- All 13 target row counts match the approved package; every target row has the new batch ID.
- All reported monetary totals equal the approved input totals, including billing total 567,896.00, paid amount 409,614.00, balance 158,282.00, and payment amount 409,614.00.
- All 13 exports have the expected headers, row counts, and SHA-256 hashes matching the approved input and manifest.
- The pre-refresh backup's SHA-256 matches its manifest.
- All 13 table logs contain the matching run/batch/transformation identifiers, code version, SUCCESS status, and null error fields.

The verification made zero warehouse writes. Its sanitized result is retained at `loaded/_verification/spartment-load-2026-12-02-134411-2a4e040e.json`. The individual live backup was verified for readability and integrity; restoration was tested separately in the disposable regression databases, not by restoring over the live warehouse.

## Regression checks

Command executed after the table-log improvements:

```powershell
.\.venv\Scripts\python.exe tools/test_stage3.py --pg-bin 'C:/Program Files/PostgreSQL/18/bin'
```

Result: **63 tests passed, zero failures, zero skips, in 93.858 seconds**. The runner used an isolated, disposable local PostgreSQL cluster and removed it afterward. Coverage includes transformation integration, success/no-op, rollback, schema compatibility/migration, capacity holds, restricted roles, backup restoration, recovery, retention, exports, and scheduler callback guards.

Existing success and forced-rollback tests now verify that individual table logs contain the run/batch/transformation context, code version, overall status, and sanitized error fields. The earlier focused Load run also passed all 18 tests. The 17 PowerShell blocks in the run guide were parsed successfully; this syntax check did not execute the live commands.

## Local evidence locations

- `rawdata/_handover/spartment-extract-2026-12-02-1327.json`
- `transformed/_handover/spartment-transform-2026-12-02-1328.json`
- `transformed/_validation/spartment-transform-2026-12-02-1328.json`
- `logs/spartment-transformation/2026-12-02/spartment-transform-2026-12-02-1328.json`
- `loaded/_handover/spartment-load-2026-12-02-133037-045ab4d1.json`
- `loaded/_handover/spartment-load-2026-12-02-133628-0bb572ca.json`
- `loaded/_handover/spartment-load-2026-12-02-134411-2a4e040e.json`
- `loaded/_verification/spartment-load-2026-12-02-134411-2a4e040e.json`
- `logs/spartment-load/2026-12-02/` for the run summaries and individual table logs

Generated datasets, credentials, and detailed execution artifacts remain ignored by Git. This summary is suitable for repository review. Scheduling is not activated or claimed as demonstrated.

At execution time, GitHub issue details were unavailable. A later repository audit confirmed that issues [#2](https://github.com/Ercklyg/Spartment-pipeline/issues/2), [#8](https://github.com/Ercklyg/Spartment-pipeline/issues/8), and [#10](https://github.com/Ercklyg/Spartment-pipeline/issues/10) exist and are closed. Their timelines contain connection events; this observation does not establish complete requirement-to-file traceability. Issue descriptions, checklists, and pull-request metadata were not changed by the documentation cleanup.
