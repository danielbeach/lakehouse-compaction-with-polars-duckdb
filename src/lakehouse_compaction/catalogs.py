"""Connections to the Unity Catalog Iceberg REST endpoint and to external Delta tables.

Both credential types expire (OAuth token ~1h, vended S3 creds ~1h), so long-running
loaders go through these caches, which rebuild connections before expiry.
"""

from __future__ import annotations

import time

from pyiceberg.catalog.rest import RestCatalog
from pyiceberg.table import Table as IcebergTable

from .config import Settings
from .databricks import Databricks, VendedDeltaCredentials

REFRESH_SECONDS = 30 * 60
EXPIRY_MARGIN_SECONDS = 5 * 60


def uc_iceberg_catalog(dbx: Databricks) -> RestCatalog:
    """PyIceberg REST catalog over Unity Catalog. `warehouse` is the UC catalog name."""
    return RestCatalog(
        "uc",
        **{
            "uri": dbx.iceberg_rest_uri,
            "warehouse": dbx.settings.catalog,
            "token": dbx.token(),
            "header.X-Iceberg-Access-Delegation": "vended-credentials",
        },
    )


class IcebergTables:
    """Caches loaded pyiceberg tables; reconnects every 30 min (token + vended creds)."""

    def __init__(self, dbx: Databricks):
        self.dbx = dbx
        self._catalog: RestCatalog | None = None
        self._tables: dict[str, IcebergTable] = {}
        self._connected_at = 0.0

    @property
    def catalog(self) -> RestCatalog:
        if self._catalog is None or time.monotonic() - self._connected_at > REFRESH_SECONDS:
            self._catalog = uc_iceberg_catalog(self.dbx)
            self._tables = {}
            self._connected_at = time.monotonic()
        return self._catalog

    def reconnect(self) -> None:
        """Force a new catalog (fresh token + vended creds) on next access."""
        self._catalog = None

    def get(self, name: str) -> IcebergTable:
        catalog = self.catalog  # may reset the cache
        if name not in self._tables:
            self._tables[name] = catalog.load_table((self.dbx.settings.schema, name))
        return self._tables[name]


class DeltaCredentials:
    """Caches vended S3 credentials per Delta table until shortly before they expire."""

    def __init__(self, dbx: Databricks, settings: Settings):
        self.dbx = dbx
        self.settings = settings
        self._cache: dict[str, VendedDeltaCredentials] = {}

    def get(self, name: str) -> VendedDeltaCredentials:
        creds = self._cache.get(name)
        if creds is None or creds.expires_at - time.time() < EXPIRY_MARGIN_SECONDS:
            full_name = f"{self.settings.catalog}.{self.settings.schema}.{name}"
            creds = self._cache[name] = self.dbx.delta_credentials(full_name)
        return creds
