"""File-layout stats for a table: how many data files, how big, how many commits."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import DeltaTable
from pyiceberg.table import Table as IcebergTable

MB = 1024 * 1024


@dataclass
class TableStats:
    data_files: int
    total_bytes: int
    rows: int
    commits: int  # Iceberg last sequence number / Delta log versions

    @property
    def avg_file_mb(self) -> float:
        return self.total_bytes / self.data_files / MB if self.data_files else 0.0

    def as_dict(self) -> dict:
        return {**asdict(self), "avg_file_mb": round(self.avg_file_mb, 3)}

    def __str__(self) -> str:
        return (
            f"{self.data_files:>7,} files  {self.total_bytes / MB:>10,.1f} MB  "
            f"avg {self.avg_file_mb:>8.3f} MB  {self.rows:>12,} rows  {self.commits:>6,} commits"
        )


def _sum(table: pa.Table, column: str) -> int:
    return int(pc.sum(table[column]).as_py() or 0) if table.num_rows else 0


def iceberg_stats(table: IcebergTable) -> TableStats:
    table = table.refresh()
    files = table.inspect.files()
    data = files.filter(pc.equal(files["content"], 0))  # 0 = data, 1/2 = delete files
    return TableStats(
        data_files=data.num_rows,
        total_bytes=_sum(data, "file_size_in_bytes"),
        rows=_sum(data, "record_count"),
        # UC's REST catalog returns only the current snapshot, so count commits by sequence number
        commits=table.metadata.last_sequence_number,
    )


def delta_stats(location: str, storage_options: dict[str, str]) -> TableStats:
    dt = DeltaTable(location, storage_options=storage_options)
    adds = pa.table(dt.get_add_actions(flatten=True))
    return TableStats(
        data_files=adds.num_rows,
        total_bytes=_sum(adds, "size_bytes"),
        rows=_sum(adds, "num_records"),
        commits=dt.version() + 1,
    )
