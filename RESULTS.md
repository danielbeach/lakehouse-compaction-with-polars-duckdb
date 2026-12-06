# Results: Polars vs DuckDB compaction on Iceberg and Delta (Unity Catalog)

**Run date:** 2026-12-04
**Machine:** MacBook, Apple Silicon, 14 cores, 24 GB RAM, home network → AWS us-east-1
**Versions:** Polars 2.2.0 · DuckDB 2.0.1 · PyIceberg 0.12.0 · deltalake (delta-rs) 1.7.0 · Databricks Unity Catalog
**Raw data:** [`results/results.jsonl`](results/results.jsonl)

## TL;DR

- **Both tools turned 1,030 tiny files into a handful of right-sized ones on every table.** No rows were lost or changed. Databricks SQL returns an identical row count, distinct-serial count, failure sum and row hash for all four tables afterwards.
- **Iceberg: DuckDB won.** 116.9 s vs 181.7 s (about 1.55× faster), using 3.8 GB vs 5.1 GB peak memory. Both ran *real* Iceberg compaction (binpack → `REPLACE` snapshot), and Unity Catalog accepted both commits.
- **Delta: neither tool can actually compact Delta.** Polars has no OPTIMIZE; it can stream-rewrite the whole table (`sink_delta(mode="overwrite")`, 62.2 s → 8 files). DuckDB can't write to an existing Delta table at all; it can read it while delta-rs writes it back (53.2 s → 3 files).
- **Managed Delta in Unity Catalog can't be compacted from outside Databricks at all.** Databricks blocks it. The Delta half of this benchmark only works because the Delta tables are *external* tables.
- A laptop does this comfortably: about 1–3 minutes and 4–6 GB of RAM to compact about 10M rows / 1,030 files, with zero DBUs.

## Setup

| | |
|---|---|
| Data | [Backblaze Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data), 197 columns |
| Base load | 30 days (2024-10-01 → 10-30), **one commit per day**: 30 files of about 300k rows |
| Trickle load | 1,000 commits of **1,000 rows each**: the small-file problem |
| Per table | **9,786,880 rows · 1,030 data files · ~1,030 commits** |
| Tables | 4 in `confessions.compaction`: managed Iceberg v2 ×2, external Delta ×2 (see [`sql/`](sql/)) |
| Twins | each format's `…_polars` / `…_duckdb` pair got identical commits in identical order, so both started from a byte-identical layout |
| Settings | target file size 128 MB, min input files 2, predictive optimization **off** |
| Writers | loads went through PyIceberg (Iceberg REST) and delta-rs (vended S3 credentials) |

Each compaction ran on its own, with nothing else running on the laptop. The time measured is the compaction call only. File stats are collected before and after, outside the timer.

## Results

| Table | Tool / method | Time | Files before → after | Avg file before → after | Size before → after | Peak RAM (GiB) |
|---|---|--:|--:|--:|--:|--:|
| `backblaze_iceberg_polars` | Polars `CALL rewrite_data_files` | **181.7 s** | 1,030 → **3** | 0.36 → 93.8 MB | 369.6 → 281.5 MB | 5.1 GB |
| `backblaze_iceberg_duckdb` | DuckDB `iceberg_rewrite_data_files` | **116.9 s** | 1,030 → **3** | 0.36 → 88.2 MB | 369.6 → 264.6 MB | 3.8 GB |
| `backblaze_delta_polars` | Polars `sink_delta(mode="overwrite")` | **62.2 s** | 1,030 → **8** | 0.41 → 35.2 MB | 425.9 → 282.0 MB | 3.9 GB |
| `backblaze_delta_duckdb` | DuckDB read + delta-rs overwrite | **53.2 s** | 1,030 → **3** | 0.41 → 113.2 MB | 425.9 → 339.6 MB | 5.9 GB |

### Time taken
![Compaction time](results/compaction_time.png)

### Number of files before and after
![Data files before and after](results/compaction_files.png)

### Average file size before and after
![Average file size](results/compaction_avg_file_size.png)

### Peak memory
![Peak memory](results/compaction_memory.png)

### What each tool supports
![Support matrix](results/support_matrix.png)

## Reading the results

**Iceberg: an apples-to-apples fight, and DuckDB wins it.**
- Both tools now have a native binpack `rewrite_data_files`:
  - Polars added SQL `CALL system.rewrite_data_files` in 2.2.
  - DuckDB added `iceberg_rewrite_data_files` in 2.0.
- Both read all 1,030 files (387.6 MB rewritten), wrote 3 files, and committed a single Iceberg `REPLACE` snapshot through the Unity Catalog REST catalog.
- DuckDB was 36% faster, used about 1.3 GB less memory, and its output was 6% smaller (both use ZSTD, which Unity Catalog enforces for Iceberg).

**Delta: a different fight, because neither tool has OPTIMIZE.**
- The Polars path is pure Polars: a streaming `scan_delta → sink_delta(mode="overwrite")`.
  - Polars' native Delta sink rolls files at about 2 GiB of *in-memory* data, and that size isn't configurable on this path. That's why it produced 8 files of 35 MB, not 3 of about 100 MB.
- The DuckDB path is DuckDB reading (`delta_scan`) and delta-rs writing.
  - delta-rs defaults to **SNAPPY**; every other writer here used **ZSTD**. That's why the DuckDB Delta table is the largest after compaction (339.6 MB vs 282.0 MB).
  - It also used the most memory (5.9 GB). The likely cause, not profiled: delta-rs buffers 1,048,576-row row groups (visible in the output files) on top of DuckDB's own Arrow batches.
- Both commit a Delta `WRITE` (overwrite) that rewrites every row. A real `OPTIMIZE` rewrites only the small files and is flagged as a data-neutral change to downstream readers. delta-rs has a real one (`DeltaTable.optimize.compact()`, available here as `compact_delta_polars.py --method optimize`). It just isn't Polars or DuckDB.

**Why Iceberg compaction took 2–3× longer than Delta:**
- Iceberg compaction also writes new manifests and commits through the Unity Catalog REST catalog. Delta writes one JSON log entry straight to S3.
- Probably also: the binpack planners do more work than a blind full rewrite (they select files by size and group them). I didn't profile where the time went.
- **Compare tools within a format, not across formats.**

**Compaction also shrank the tables (20–34%).** 1,000-row Parquet files compress badly, and each one carries a 197-column footer. The old files are still on S3 until snapshot expiry (Iceberg; done by Unity Catalog) or `VACUUM` (Delta).

## What broke along the way (worth knowing)

1. **Managed Delta tables are off limits.**
   - Databricks rejects OPTIMIZE and VACUUM from external engines on managed Delta tables.
   - delta-rs refuses to optimize catalog-managed tables.
   - DuckDB can only `INSERT` into them.
   - **Fix:** external Delta tables registered in Unity Catalog on an S3 external location.
2. **Unity Catalog accepted external Iceberg compaction commits,** even though its docs say external engines can't do "table maintenance". In practice that means snapshot expiry and orphan-file removal, which stay Unity Catalog's job.
3. **The first Polars Iceberg compaction failed at the very last step,** with `CommitStateUnknownException`, caused by `RemoteDisconnected`.
   - The rewrite spent about 3 minutes on S3 while the pooled HTTP connection to the catalog sat idle. Databricks closed it, and the commit `POST` died.
   - Nothing landed: the table was unchanged and its sequence number didn't move. It was safe to re-run.
   - **Fix:** `Connection: close` on the catalog session (in `compact_iceberg_polars.py`). The timed run above is the successful re-run.
   - DuckDB uses its own HTTP client and didn't hit this.
4. **The OAuth token expired mid-load** (`403 Invalid Token`) because Databricks CLI v0.286 hands out stale cached tokens.
   - The loader now reconnects and retries on 401/403.
   - Use CLI ≥ 0.296.
5. **Iceberg commits through Unity Catalog are slow-ish:** about 2.5 s per append vs about 1.2 s per Delta commit. 2,000 trickle commits took about 80 minutes.
6. **The Unity Catalog REST catalog returns only the current snapshot,** so counting snapshots says "1". Commit counts here use the table's sequence number.

## Caveats

- **n = 1 per tool,** over a home internet connection to S3. Expect ±10–20% run-to-run noise from the network. The Iceberg gap (55 s) is well outside that; the Delta gap (9 s) isn't.
- **"Target file size" isn't identical across engines.** DuckDB and delta-rs honored 128 MB on disk fairly closely. Polars' Iceberg rewrite produced about 94 MB files. Polars' Delta sink ignores the target entirely.
- **Iceberg v2 only.** Both tools' compaction rejects v3 tables (as of Polars 2.2.0 and DuckDB 2.0.1; DuckDB nightly has v3 support).
- **Unpartitioned, unclustered tables.** Compacting per partition (`where =>` in Polars, partitioned specs in DuckDB) is untested here.

## Bottom line

**For Iceberg, both tools can do proper, catalog-committed compaction from a laptop.** DuckDB was faster and lighter on memory. Polars is a perfectly good second choice if your pipelines are already Polars.

**For Delta, neither tool is a compaction tool.** Use delta-rs `optimize.compact()` directly (it's what Polars depends on anyway), or Databricks itself for managed tables.

A LHA (Lakehouse administrator) on a budget can keep Iceberg tables tidy with a cron job and a 24 GB laptop.

## Reproduce

```bash
uv run scripts/setup_tables.py
uv run scripts/load_data.py --format iceberg --phase base    --base-files 30
uv run scripts/load_data.py --format iceberg --phase trickle --max-commits 1000
uv run scripts/load_data.py --format delta   --phase base    --base-files 30
uv run scripts/load_data.py --format delta   --phase trickle --max-commits 1000
uv run scripts/table_stats.py
uv run scripts/compact_iceberg_polars.py
uv run scripts/compact_iceberg_duckdb.py
uv run scripts/compact_delta_polars.py
uv run scripts/compact_delta_duckdb.py
uv run scripts/plot_results.py && uv run scripts/plot_support_matrix.py
```
