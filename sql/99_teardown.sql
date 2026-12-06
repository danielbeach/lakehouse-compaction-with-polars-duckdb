-- Rendered by scripts/setup_tables.py --teardown
-- Dropping EXTERNAL Delta tables does NOT delete their files under ${DELTA_ROOT};
-- remove those yourself (e.g. aws s3 rm --recursive) if you want a clean slate.

DROP TABLE IF EXISTS ${CATALOG}.${SCHEMA}.backblaze_iceberg_polars;
DROP TABLE IF EXISTS ${CATALOG}.${SCHEMA}.backblaze_iceberg_duckdb;
DROP TABLE IF EXISTS ${CATALOG}.${SCHEMA}.backblaze_delta_polars;
DROP TABLE IF EXISTS ${CATALOG}.${SCHEMA}.backblaze_delta_duckdb;
