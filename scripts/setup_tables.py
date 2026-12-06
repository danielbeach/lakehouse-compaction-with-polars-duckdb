"""Create the schema + 4 tables in Unity Catalog, grant external access, verify writability.

    uv run scripts/setup_tables.py --dry-run     # print rendered SQL only
    uv run scripts/setup_tables.py               # run it
    uv run scripts/setup_tables.py --teardown --yes
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from string import Template

from lakehouse_compaction.catalogs import uc_iceberg_catalog
from lakehouse_compaction.config import ENGINES, Settings, table_name
from lakehouse_compaction.databricks import Databricks

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SETUP_FILES = ["00_schema.sql", "01_iceberg_tables.sql", "02_delta_tables.sql", "03_grants.sql"]
TEARDOWN_FILES = ["99_teardown.sql"]

# Delta writer features delta-rs 1.7 cannot handle.
DELTA_RS_BLOCKERS = {"rowTracking", "clustering", "identityColumns", "catalogManaged"}


def render(file: str, values: dict[str, str]) -> list[str]:
    text = Template((SQL_DIR / file).read_text()).substitute(values)
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))
    return [s.strip() for s in body.split(";") if s.strip()]


def verify(dbx: Databricks, settings: Settings) -> None:
    print("\n-- verify: Iceberg tables via UC Iceberg REST (PyIceberg)")
    catalog = uc_iceberg_catalog(dbx)
    for engine in ENGINES:
        tbl = catalog.load_table((settings.schema, table_name("iceberg", engine)))
        ok = "OK" if tbl.metadata.format_version == 2 else "WARN: Polars/DuckDB compaction need v2"
        print(f"  {tbl.name()}  format-version={tbl.metadata.format_version}  {ok}")

    print("-- verify: Delta tables (protocol + vended READ_WRITE credentials)")
    for engine in ENGINES:
        full = settings.full_name("delta", engine)
        detail = dbx.sql(f"DESCRIBE DETAIL {full}")[0]
        raw = detail.get("tableFeatures") or "[]"
        try:
            features = set(json.loads(raw))
        except json.JSONDecodeError:
            features = {f.strip(" \"'") for f in raw.strip("[]").split(",") if f.strip()}
        blockers = features & DELTA_RS_BLOCKERS
        creds = dbx.delta_credentials(full)
        status = f"BLOCKED for delta-rs by {sorted(blockers)}" if blockers else "OK"
        print(f"  {full}  writer v{detail['minWriterVersion']}  features={sorted(features)}  {status}")
        print(f"    location={creds.location}  (vended creds OK)")
        if blockers:
            print(f"    fix: ALTER TABLE {full} DROP FEATURE <feature>")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print SQL, don't execute")
    parser.add_argument("--teardown", action="store_true", help="DROP the 4 tables")
    parser.add_argument("--yes", action="store_true", help="confirm --teardown")
    parser.add_argument("--skip-verify", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    dbx = Databricks(settings)
    principal = dbx.current_user()
    print(f"workspace={dbx.host}  user={principal}  target={settings.catalog}.{settings.schema}")

    values = {
        "CATALOG": settings.catalog,
        "SCHEMA": settings.schema,
        "DELTA_ROOT": settings.delta_root,
        "PRINCIPAL": principal,
    }
    files = TEARDOWN_FILES if args.teardown else SETUP_FILES
    if args.teardown and not (args.yes or args.dry_run):
        raise SystemExit("--teardown drops all 4 tables; re-run with --yes to confirm")

    for file in files:
        for statement in render(file, values):
            first_line = statement.splitlines()[0]
            if args.dry_run:
                print(f"\n-- {file}\n{statement};")
                continue
            print(f"[{file}] {first_line}")
            dbx.sql(statement)

    if not (args.dry_run or args.teardown or args.skip_verify):
        verify(dbx, settings)


if __name__ == "__main__":
    main()
