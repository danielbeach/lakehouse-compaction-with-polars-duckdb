"""Compact the managed Iceberg table backblaze_iceberg_duckdb with DuckDB.

DuckDB (>= 2.0) attaches Unity Catalog's Iceberg REST endpoint and runs the iceberg
extension's native `iceberg_rewrite_data_files`: bin-packs small files into
target-size files and commits one REPLACE snapshot. Iceberg v2 only in DuckDB 2.0.1.

    uv run scripts/compact_iceberg_duckdb.py [--target-file-size-mb 128] [--memory-limit 8GB]
"""

from __future__ import annotations

import argparse

import duckdb

from lakehouse_compaction.bench import run_compaction
from lakehouse_compaction.catalogs import uc_iceberg_catalog
from lakehouse_compaction.config import Settings, table_name
from lakehouse_compaction.databricks import Databricks
from lakehouse_compaction.stats import iceberg_stats

TABLE = table_name("iceberg", "duckdb")


def sql_str(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def connect(dbx: Databricks, memory_limit: str | None) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.sql("INSTALL iceberg; LOAD iceberg; INSTALL httpfs; LOAD httpfs;")
    if memory_limit:
        con.sql(f"SET memory_limit = {sql_str(memory_limit)}")
    con.sql(f"CREATE SECRET uc_iceberg (TYPE iceberg, TOKEN {sql_str(dbx.token())})")
    con.sql(
        f"""
        ATTACH {sql_str(dbx.settings.catalog)} AS uc (
            TYPE iceberg,
            SECRET uc_iceberg,
            URI {sql_str(dbx.iceberg_rest_uri)},
            ACCESS_DELEGATION_MODE 'vended_credentials'
        )
        """
    )
    return con


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target-file-size-mb", type=int, default=128)
    parser.add_argument("--min-input-files", type=int, default=2)
    parser.add_argument("--memory-limit", help="DuckDB memory_limit, e.g. 8GB")
    args = parser.parse_args()

    settings = Settings.from_env()
    dbx = Databricks(settings)
    con = connect(dbx, args.memory_limit)
    catalog = uc_iceberg_catalog(dbx)  # PyIceberg only for the before/after file stats

    def stats():
        return iceberg_stats(catalog.load_table((settings.schema, TABLE)))

    def compact():
        rel = con.sql(
            f"""
            CALL iceberg_rewrite_data_files(
                'uc.{settings.schema}.{TABLE}',
                target_file_size_bytes => '{args.target_file_size_mb}MB',
                min_input_files        => {args.min_input_files}
            )
            """
        )
        return [dict(zip(rel.columns, row)) for row in rel.fetchall()]

    run_compaction(
        fmt="iceberg",
        engine="duckdb",
        method="iceberg_rewrite_data_files",
        target_file_size_mb=args.target_file_size_mb,
        stats=stats,
        compact=compact,
    )


if __name__ == "__main__":
    main()
