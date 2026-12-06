"""Load Backblaze CSVs into the twin tables of one format, in two phases.

  base    : the first --base-files days, ONE commit per day (~300k rows each).
            A realistic, reasonably laid-out starting point.
  trickle : the following days in --batch-size row micro-batches, ONE commit per batch,
            up to --max-commits. This is the small-file problem we want to compact.

Every batch goes to BOTH tables of the format (…_polars and …_duckdb) in the same order,
so the twins have identical data and identical file layouts before compaction.

Progress is checkpointed per table in .state/, so re-running resumes where it stopped
and raising --max-commits later appends more trickle commits.

    uv run scripts/load_data.py --format iceberg --phase base
    uv run scripts/load_data.py --format iceberg --phase trickle --max-commits 1000
    (run --format delta in a second terminal; the formats are independent)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from lakehouse_compaction.catalogs import DeltaCredentials, IcebergTables
from lakehouse_compaction.config import ENGINES, Format, Settings, table_name
from lakehouse_compaction.databricks import Databricks
from lakehouse_compaction.source import discover_files, micro_batches, read_day
from lakehouse_compaction.writers import DeltaWriter, IcebergWriter, Writer

STATE_DIR = Path(".state")


class State:
    """Per-table progress: base days committed + trickle commits made."""

    def __init__(self, table: str):
        self.path = STATE_DIR / f"{table}.json"
        data = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.base_files: list[str] = data.get("base_files", [])
        self.trickle_commits: int = data.get("trickle_commits", 0)

    def save(self) -> None:
        STATE_DIR.mkdir(exist_ok=True)
        payload = {"base_files": self.base_files, "trickle_commits": self.trickle_commits}
        self.path.write_text(json.dumps(payload, indent=2))


def make_writer(fmt: Format, settings: Settings, dbx: Databricks) -> Writer:
    if fmt == "iceberg":
        return IcebergWriter(IcebergTables(dbx))
    return DeltaWriter(DeltaCredentials(dbx, settings))


def load_base(files: list[Path], writer: Writer, states: dict[str, State]) -> None:
    for path in files:
        pending = [t for t, s in states.items() if path.name not in s.base_files]
        if not pending:
            continue
        day = read_day(path)
        for table in pending:
            started = time.perf_counter()
            writer.append(table, day, tag=f"base/{path.name}")
            states[table].base_files.append(path.name)
            states[table].save()
            print(f"  {table} <- {path.name}  {day.num_rows:,} rows  {time.perf_counter() - started:.1f}s")


def load_trickle(
    files: list[Path], writer: Writer, states: dict[str, State], batch_size: int, max_commits: int
) -> None:
    if min(s.trickle_commits for s in states.values()) >= max_commits:
        print(f"  already at {max_commits} trickle commits; raise --max-commits to add more")
        return
    commit = 0
    started = time.perf_counter()
    for path in files:
        for batch in micro_batches(read_day(path), batch_size):
            if commit >= max_commits:
                return
            for table, state in states.items():
                if state.trickle_commits > commit:
                    continue  # this table already has this batch (resume)
                writer.append(table, batch, tag=f"trickle/{commit}")
                state.trickle_commits = commit + 1
                state.save()
            commit += 1
            if commit % 50 == 0:
                rate = commit / (time.perf_counter() - started)
                print(f"  batch {commit:,}/{max_commits:,}  ({path.name})  {rate:.2f} batches/s")


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)  # live progress when redirected to a log
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--format", choices=["iceberg", "delta"], required=True)
    parser.add_argument("--phase", choices=["base", "trickle"], required=True)
    parser.add_argument("--base-files", type=int, default=30, help="days bulk-loaded in base phase (default 30 ≈ 10M rows)")
    parser.add_argument("--batch-size", type=int, default=1000, help="rows per trickle commit (default 1000)")
    parser.add_argument("--max-commits", type=int, default=1000, help="trickle commits per table (default 1000)")
    args = parser.parse_args()

    settings = Settings.from_env()
    dbx = Databricks(settings)
    files = discover_files(settings.data_dir)
    base_files, trickle_files = files[: args.base_files], files[args.base_files :]

    tables = [table_name(args.format, engine) for engine in ENGINES]
    states = {t: State(t) for t in tables}
    writer = make_writer(args.format, settings, dbx)
    print(f"{args.phase}: {', '.join(tables)}  ({len(files)} files found)")

    if args.phase == "base":
        load_base(base_files, writer, states)
    else:
        load_trickle(trickle_files, writer, states, args.batch_size, args.max_commits)
    print("done.")


if __name__ == "__main__":
    main()
