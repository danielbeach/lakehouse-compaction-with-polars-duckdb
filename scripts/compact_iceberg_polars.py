"""Compact the managed Iceberg table backblaze_iceberg_polars with Polars.

Methods
  rewrite   (default) Polars SQL `CALL system.rewrite_data_files` (Polars >= 2.2).
            Real Iceberg compaction: bin-packs small files, commits one REPLACE snapshot.
  overwrite scan_iceberg(...).sink_iceberg(mode="overwrite"): stream-rewrite the whole
            table into new files, commits one OVERWRITE snapshot. The "brute force" way.

Old files stay referenced by older snapshots; expiring snapshots / removing orphans on a
UC managed Iceberg table is Unity Catalog's job (external engines aren't allowed to).

    uv run scripts/compact_iceberg_polars.py [--method rewrite|overwrite] [--target-file-size-mb 128]
"""

from __future__ import annotations

import argparse

import polars as pl

from lakehouse_compaction.bench import MB, run_compaction
from lakehouse_compaction.catalogs import uc_iceberg_catalog
from lakehouse_compaction.config import Settings, table_name
from lakehouse_compaction.databricks import Databricks
from lakehouse_compaction.stats import iceberg_stats

TABLE = table_name("iceberg", "polars")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--method", choices=["rewrite", "overwrite"], default="rewrite")
    parser.add_argument("--target-file-size-mb", type=int, default=128)
    parser.add_argument("--min-input-files", type=int, default=2)
    args = parser.parse_args()

    settings = Settings.from_env()
    catalog = uc_iceberg_catalog(Databricks(settings))
    # The rewrite spends minutes on S3 while the catalog connection sits idle; Databricks
    # drops idle keep-alive connections, and the final commit POST then dies with
    # RemoteDisconnected. Use a fresh connection per catalog request instead.
    catalog._session.headers["Connection"] = "close"
    identifier = f"{settings.schema}.{TABLE}"

    def stats():
        return iceberg_stats(catalog.load_table(identifier))

    def rewrite():
        ctx = pl.SQLContext()
        ctx.register_catalog("uc", catalog)
        result = ctx.execute(
            f"""
            CALL uc.system.rewrite_data_files(
                table   => '{identifier}',
                options => map(
                    'target-file-size-bytes', '{args.target_file_size_mb * MB}',
                    'min-input-files',        '{args.min_input_files}'
                )
            )
            """,
            eager=True,
        )
        return result.to_dicts()

    def overwrite():
        table = catalog.load_table(identifier)
        pl.scan_iceberg(table).sink_iceberg(table, mode="overwrite")
        return None

    run_compaction(
        fmt="iceberg",
        engine="polars",
        method=args.method,
        target_file_size_mb=args.target_file_size_mb,
        stats=stats,
        compact=rewrite if args.method == "rewrite" else overwrite,
    )


if __name__ == "__main__":
    main()
