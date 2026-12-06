"""Compact the external Delta table backblaze_delta_duckdb with DuckDB (+ delta-rs).

DuckDB can read Delta (delta_scan) but cannot UPDATE / DELETE / overwrite / OPTIMIZE a
Delta table -- it can only create and append. So the closest thing to "DuckDB compaction"
is: DuckDB streams the table out as Arrow record batches, and delta-rs writes them back
with mode="overwrite" into target-size files. DuckDB does the read; delta-rs does the
write + commit. Commits a WRITE (overwrite) version; old files stay until VACUUM.

    uv run scripts/compact_delta_duckdb.py [--target-file-size-mb 128] [--memory-limit 8GB]
"""

from __future__ import annotations

import argparse

import duckdb
from deltalake import write_deltalake

from lakehouse_compaction.bench import MB, run_compaction
from lakehouse_compaction.config import Settings
from lakehouse_compaction.databricks import Databricks
from lakehouse_compaction.stats import delta_stats


def sql_str(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target-file-size-mb", type=int, default=128)
    parser.add_argument("--memory-limit", help="DuckDB memory_limit, e.g. 8GB")
    args = parser.parse_args()

    settings = Settings.from_env()
    creds = Databricks(settings).delta_credentials(settings.full_name("delta", "duckdb"))
    location, opts = creds.location, creds.storage_options

    con = duckdb.connect()
    con.sql("INSTALL delta; LOAD delta; INSTALL httpfs; LOAD httpfs;")
    if args.memory_limit:
        con.sql(f"SET memory_limit = {sql_str(args.memory_limit)}")
    con.sql(
        f"""
        CREATE SECRET uc_vended (
            TYPE s3,
            KEY_ID        {sql_str(opts["AWS_ACCESS_KEY_ID"])},
            SECRET        {sql_str(opts["AWS_SECRET_ACCESS_KEY"])},
            SESSION_TOKEN {sql_str(opts["AWS_SESSION_TOKEN"])},
            REGION        {sql_str(opts["AWS_REGION"])}
        )
        """
    )

    def compact():
        reader = con.sql(f"SELECT * FROM delta_scan({sql_str(location)})").to_arrow_reader()
        write_deltalake(
            location,
            reader,
            mode="overwrite",
            storage_options=opts,
            target_file_size=args.target_file_size_mb * MB,
        )
        return None

    run_compaction(
        fmt="delta",
        engine="duckdb",
        method="duckdb_read+deltars_overwrite",
        target_file_size_mb=args.target_file_size_mb,
        stats=lambda: delta_stats(location, opts),
        compact=compact,
    )


if __name__ == "__main__":
    main()
