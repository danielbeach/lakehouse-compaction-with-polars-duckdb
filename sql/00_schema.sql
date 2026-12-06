-- Rendered by scripts/setup_tables.py: ${CATALOG}, ${SCHEMA}, ${DELTA_ROOT}, ${PRINCIPAL} come from .env

CREATE SCHEMA IF NOT EXISTS ${CATALOG}.${SCHEMA}
COMMENT 'Polars vs DuckDB compaction benchmark on Iceberg + Delta (Backblaze drive stats)';
