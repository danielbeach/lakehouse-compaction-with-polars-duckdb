import re
from pathlib import Path

import pytest

from lakehouse_compaction.schema import ARROW_SCHEMA, COLUMN_NAMES, COLUMNS
from lakehouse_compaction.source import micro_batches, read_day

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = sorted(ROOT.glob("data_Q*/*.csv")) or sorted(ROOT.glob("data/data_Q*/*.csv"))


def ddl_columns_in(sql_file: str) -> list[list[str]]:
    """Column names of each CREATE TABLE in a sql/ template."""
    text = (ROOT / "sql" / sql_file).read_text()
    blocks = re.findall(r"CREATE TABLE[^(]+\((.*?)\n\)", text, flags=re.S)
    return [[line.strip().split()[0] for line in b.strip().splitlines()] for b in blocks]


@pytest.mark.parametrize("sql_file", ["01_iceberg_tables.sql", "02_delta_tables.sql"])
def test_ddl_matches_schema(sql_file):
    tables = ddl_columns_in(sql_file)
    assert len(tables) == 2
    for cols in tables:
        assert cols == COLUMN_NAMES


def test_schema_shape():
    assert len(COLUMNS) == 197


@pytest.mark.skipif(not SAMPLE, reason="Backblaze CSVs not present")
@pytest.mark.parametrize("path", [SAMPLE[0], SAMPLE[-1]] if SAMPLE else [], ids=lambda p: p.name)
def test_csv_header_and_parse(path):
    header = path.open().readline().strip().split(",")
    assert header == COLUMN_NAMES
    table = read_day(path)
    assert table.schema == ARROW_SCHEMA
    assert table.num_rows > 100_000
    sizes = [b.num_rows for b in micro_batches(table, 1000)]
    assert set(sizes[:-1]) == {1000} and sum(sizes) == table.num_rows
