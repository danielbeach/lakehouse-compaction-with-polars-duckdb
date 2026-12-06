"""Read Backblaze daily CSVs into Arrow and slice them into fixed-size micro-batches."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv

from .schema import ARROW_SCHEMA, COLUMN_NAMES


def discover_files(data_dir: Path) -> list[Path]:
    """All daily files across quarter folders, in date order (file names are YYYY-MM-DD.csv)."""
    files = sorted(data_dir.glob("data_Q*/*.csv"), key=lambda p: p.name)
    if not files:
        raise SystemExit(f"No data_Q*/*.csv files under {data_dir.resolve()}")
    return files


def read_day(path: Path) -> pa.Table:
    """One day of drive stats (~300k rows) as an Arrow table with the canonical schema."""
    table = pacsv.read_csv(
        path,
        read_options=pacsv.ReadOptions(block_size=64 << 20),
        convert_options=pacsv.ConvertOptions(
            column_types=ARROW_SCHEMA,
            include_columns=COLUMN_NAMES,
            strings_can_be_null=True,  # empty pod_slot_num etc. -> NULL
        ),
    )
    return table.select(COLUMN_NAMES).cast(ARROW_SCHEMA).combine_chunks()


def micro_batches(table: pa.Table, batch_size: int) -> Iterator[pa.Table]:
    """Exact-size slices (the last one may be short). Zero-copy."""
    for offset in range(0, table.num_rows, batch_size):
        yield table.slice(offset, batch_size)
