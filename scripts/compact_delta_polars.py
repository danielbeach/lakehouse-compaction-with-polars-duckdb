"""Compact the external Delta table backblaze_delta_polars with Polars.

Polars has no OPTIMIZE. Two honest options:

  rewrite  (default) Pure Polars: scan_delta(...).sink_delta(mode="overwrite").
           Streams the whole table into new, large files (Polars' native Delta sink,
           ~2 GiB in-memory per file -- not tunable on this path). Commits a WRITE
           (overwrite) version; every row is rewritten.
  optimize delta-rs `DeltaTable.optimize.compact()` -- the library Polars uses for Delta.
           Real bin-packing compaction, commits an OPTIMIZE version. Not Polars code,
           but it is what you'd reach for in a Polars stack.

Old files stay on S3 until VACUUM (allowed here: the table is external).

    uv run scripts/compact_delta_polars.py [--method rewrite|optimize] [--target-file-size-mb 128]
"""

from __future__ import annotations

import argparse

import polars as pl
from deltalake import DeltaTable

from lakehouse_compaction.bench import MB, run_compaction
from lakehouse_compaction.config import Settings
from lakehouse_compaction.databricks import Databricks
from lakehouse_compaction.stats import delta_stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--method", choices=["rewrite", "optimize"], default="rewrite")
    parser.add_argument("--target-file-size-mb", type=int, default=128, help="optimize method only")
    args = parser.parse_args()

    settings = Settings.from_env()
    creds = Databricks(settings).delta_credentials(settings.full_name("delta", "polars"))
    location, opts = creds.location, creds.storage_options

    def rewrite():
        (
            pl.scan_delta(location, storage_options=opts)
            .sink_delta(location, mode="overwrite", storage_options=opts)
        )
        return None

    def optimize():
        dt = DeltaTable(location, storage_options=opts)
        return dt.optimize.compact(target_size=args.target_file_size_mb * MB)

    run_compaction(
        fmt="delta",
        engine="polars",
        method=args.method,
        target_file_size_mb=args.target_file_size_mb,
        stats=lambda: delta_stats(location, opts),
        compact=rewrite if args.method == "rewrite" else optimize,
    )


if __name__ == "__main__":
    main()
