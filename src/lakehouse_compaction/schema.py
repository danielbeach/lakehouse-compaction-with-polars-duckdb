"""Backblaze Drive Stats schema -- single source of truth for Arrow and SQL DDL.

197 columns: 11 drive/location columns + (normalized, raw) for 93 SMART attributes.
Identical across 2024-Q4 .. 2026-Q2 files (2026 files use LF line endings and
lower-case booleans, which the CSV reader handles).
"""

from __future__ import annotations

import pyarrow as pa

SMART_IDS: tuple[int, ...] = (
    1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 22, 23, 24, 27, 71, 82, 90,
    160, 161, 163, 164, 165, 166, 167, 168, 169, 170, 171, 172, 173, 174, 175, 176, 177,
    178, 179, 180, 181, 182, 183, 184, 187, 188, 189, 190, 191, 192, 193, 194, 195, 196,
    197, 198, 199, 200, 201, 202, 206, 210, 211, 212, 218, 220, 222, 223, 224, 225, 226,
    230, 231, 232, 233, 234, 235, 240, 241, 242, 244, 245, 246, 247, 248, 250, 251, 252,
    254, 255,
)  # fmt: skip

# (name, arrow type, Databricks SQL type)
# cluster_id / pod_id / pod_slot_num have leading zeros ("000", "0059") -> STRING.
# SMART values max out ~2.8e14, so BIGINT is safe for all of them.
_DRIVE_COLUMNS: list[tuple[str, pa.DataType, str]] = [
    ("date", pa.date32(), "DATE"),
    ("serial_number", pa.string(), "STRING"),
    ("model", pa.string(), "STRING"),
    ("capacity_bytes", pa.int64(), "BIGINT"),
    ("failure", pa.int32(), "INT"),
    ("datacenter", pa.string(), "STRING"),
    ("cluster_id", pa.string(), "STRING"),
    ("vault_id", pa.int32(), "INT"),
    ("pod_id", pa.string(), "STRING"),
    ("pod_slot_num", pa.string(), "STRING"),
    ("is_legacy_format", pa.bool_(), "BOOLEAN"),
]

COLUMNS: list[tuple[str, pa.DataType, str]] = _DRIVE_COLUMNS + [
    (f"smart_{i}_{kind}", pa.int64(), "BIGINT")
    for i in SMART_IDS
    for kind in ("normalized", "raw")
]

ARROW_SCHEMA = pa.schema([pa.field(name, dtype, nullable=True) for name, dtype, _ in COLUMNS])
COLUMN_NAMES = ARROW_SCHEMA.names


def ddl_columns(indent: str = "  ") -> str:
    """Column list for CREATE TABLE, one per line."""
    return ",\n".join(f"{indent}{name} {sql_type}" for name, _, sql_type in COLUMNS)
