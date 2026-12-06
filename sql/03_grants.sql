-- Rendered by scripts/setup_tables.py: ${CATALOG}, ${SCHEMA}, ${DELTA_ROOT}, ${PRINCIPAL} come from .env
--
-- External engines (PyIceberg, delta-rs, Polars, DuckDB) get short-lived storage
-- credentials vended by Unity Catalog. That requires EXTERNAL USE SCHEMA -- even the
-- schema owner doesn't have it implicitly. The metastore must also have
-- "External data access" enabled (Catalog Explorer -> metastore settings).

GRANT USE CATALOG ON CATALOG ${CATALOG} TO `${PRINCIPAL}`;
GRANT USE SCHEMA, EXTERNAL USE SCHEMA, SELECT, MODIFY ON SCHEMA ${CATALOG}.${SCHEMA} TO `${PRINCIPAL}`;
