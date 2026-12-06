# Polars vs DuckDB for Apache Iceberg (and Delta Lake) Compaction

**→ Results, charts and write-up: [RESULTS.md](RESULTS.md)**

Companion code for the Data Engineering Central post. Can single-node, open-source tools
do Lakehouse maintenance (compaction / OPTIMIZE) on commodity hardware, without burning
DBUs?

We take the [Backblaze Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data)
dataset and load it into **four Unity Catalog tables** in 1,000-row commits. That creates
the classic small-file problem. Then we compact each table with Polars or DuckDB.

| Table | Format | UC type | Compacted by | How |
|---|---|---|---|---|
| `backblaze_iceberg_polars` | Iceberg v2 | managed | Polars | `CALL system.rewrite_data_files` (Polars SQL, binpack → REPLACE snapshot). Alt: `scan_iceberg().sink_iceberg(mode="overwrite")` |
| `backblaze_iceberg_duckdb` | Iceberg v2 | managed | DuckDB | `CALL iceberg_rewrite_data_files(...)` (binpack → REPLACE snapshot) |
| `backblaze_delta_polars` | Delta | external | Polars | `scan_delta().sink_delta(mode="overwrite")`. Alt: delta-rs `optimize.compact()` |
| `backblaze_delta_duckdb` | Delta | external | DuckDB + delta-rs | DuckDB `delta_scan` → Arrow stream → `write_deltalake(mode="overwrite")` |

Each pair of tables of the same format (`…_polars` / `…_duckdb`) is loaded with exactly
the same commits in the same order. Both start from an identical file layout.

## What the research turned up (Dec 2026)

- **Managed Iceberg + external engines works.** PyIceberg, Polars and DuckDB all talk to
  the Unity Catalog Iceberg REST endpoint
  (`/api/2.1/unity-catalog/iceberg-rest`) with vended credentials.
- **Both tools now do *real* Iceberg compaction.**
  - Polars 2.2 added `CALL rewrite_data_files`.
  - DuckDB 2.0 added `iceberg_rewrite_data_files`.
  - Both are binpack only, and both support Iceberg v2 only. Keep the tables at v2,
    which is the Databricks default.
- **Managed Delta does not work for this.**
  - Databricks blocks OPTIMIZE and VACUUM from external engines on managed Delta tables.
  - delta-rs refuses to optimize catalog-managed tables.
  - DuckDB can only `INSERT` into them.
  - So the Delta tables are **external** tables, registered in Unity Catalog on an S3
    external location.
- **DuckDB cannot write to an existing Delta table except by appending.** No
  overwrite/update/delete/optimize. "DuckDB Delta compaction" here means DuckDB reads
  and delta-rs writes.
- **Polars has no Delta OPTIMIZE.**
  - The pure-Polars option is a full streaming rewrite.
  - delta-rs `optimize.compact()` is the library Polars uses for Delta, and is included
    as `--method optimize`.
- **External engines may not expire snapshots or remove orphan files** on managed
  Iceberg. Unity Catalog owns that.
- **Predictive optimization is disabled** on the Iceberg tables after creation. Otherwise
  Databricks may compact them before we do.

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- A Databricks workspace with Unity Catalog:
  - **External data access** enabled on the metastore (Catalog Explorer → metastore
    settings).
  - An external location covering the S3 prefix you'll use for the Delta tables. That
    prefix must not overlap the catalog's managed storage.
  - A SQL warehouse (serverless is fine) to run the DDL.
- Databricks CLI auth: `databricks auth login -p <profile>`. Use CLI ≥ 0.296 so long
  loads get refreshed tokens.
- Backblaze CSVs unzipped as `data_Q4_2024/2024-10-01.csv`, … under `DATA_DIR`.

## Run it

```bash
uv sync
cp .env.example .env              # fill in profile, catalog, schema, DELTA_ROOT, region

# 1. schema + 4 tables + grants, then checks Iceberg v2 + Delta protocol is delta-rs-writable
uv run scripts/setup_tables.py --dry-run   # look first
uv run scripts/setup_tables.py

# 2. load: base (1 commit per day) then trickle (1,000-row commits). Run formats in parallel.
uv run scripts/load_data.py --format iceberg --phase base    --base-files 30
uv run scripts/load_data.py --format iceberg --phase trickle --max-commits 1000
uv run scripts/load_data.py --format delta   --phase base    --base-files 30
uv run scripts/load_data.py --format delta   --phase trickle --max-commits 1000

# 3. inspect the damage
uv run scripts/table_stats.py

# 4. compact (each prints before/after files + time + peak RSS, appends results/results.jsonl)
uv run scripts/compact_iceberg_polars.py --target-file-size-mb 128
uv run scripts/compact_iceberg_duckdb.py --target-file-size-mb 128
uv run scripts/compact_delta_polars.py                    # or --method optimize
uv run scripts/compact_delta_duckdb.py  --target-file-size-mb 128

# 5. charts + markdown table -> results/*.png, results/results.md
uv run scripts/plot_results.py
uv run scripts/plot_support_matrix.py

# teardown (external Delta files under DELTA_ROOT are left on S3)
uv run scripts/setup_tables.py --teardown --yes
```

How long the loads take:
- `--base-files 30` is about 10M rows in 30 commits per table.
- `--max-commits 1000` is 1M rows in 1,000 tiny files per table.
- Every write goes to both twin tables, so each format's loader makes 2× the commits.
- Loads are checkpointed in `.state/`. Re-run to resume, or raise `--max-commits` to
  pile on more small files.

## Layout

```
sql/                       DDL templates (${CATALOG} etc. filled from .env)
  00_schema.sql
  01_iceberg_tables.sql    managed Iceberg + DISABLE PREDICTIVE OPTIMIZATION
  02_delta_tables.sql      external Delta, delta-rs-compatible properties
  03_grants.sql            EXTERNAL USE SCHEMA (needed for credential vending)
  99_teardown.sql
src/lakehouse_compaction/
  schema.py                197-column schema → Arrow + SQL (single source of truth)
  source.py                CSV → Arrow, exact-size micro-batches
  databricks.py            SDK auth, SQL execution, vended Delta creds
  catalogs.py              PyIceberg REST catalog + credential refresh
  writers.py               one-commit-per-call Iceberg / Delta appends
  stats.py, bench.py       file stats, timing, results log
scripts/                   setup, load, stats, 4× compaction, plots
results/                   results.jsonl (raw), charts, results.md
```

## Caveats for a fair comparison

- **"Target file size" means different things.**
  - PyIceberg and Polars measure it on in-memory Arrow bytes.
  - DuckDB and delta-rs measure it closer to on-disk parquet.
  - Polars' native Delta sink ignores it.
  - Compare the resulting file counts and sizes, not the flag.
- **Overwrite-style "compaction" rewrites every row and commits as a WRITE/OVERWRITE.**
  Binpack rewrites only the small files and commits as REPLACE/OPTIMIZE. Downstream
  incremental readers notice the difference.
- **Compaction never deletes the old files.** They remain referenced by history until
  snapshot expiry (Iceberg, done by Unity Catalog) or `VACUUM` (Delta).
