"""Print file-layout stats for all four tables (files, size, avg file size, rows, commits).

    uv run scripts/table_stats.py
"""

from __future__ import annotations

from lakehouse_compaction.catalogs import uc_iceberg_catalog
from lakehouse_compaction.config import ENGINES, Settings, table_name
from lakehouse_compaction.databricks import Databricks
from lakehouse_compaction.stats import delta_stats, iceberg_stats


def main() -> None:
    settings = Settings.from_env()
    dbx = Databricks(settings)
    catalog = uc_iceberg_catalog(dbx)
    for engine in ENGINES:
        name = table_name("iceberg", engine)
        print(f"{name:<26} {iceberg_stats(catalog.load_table((settings.schema, name)))}")
    for engine in ENGINES:
        name = table_name("delta", engine)
        creds = dbx.delta_credentials(settings.full_name("delta", engine))
        print(f"{name:<26} {delta_stats(creds.location, creds.storage_options)}")


if __name__ == "__main__":
    main()
