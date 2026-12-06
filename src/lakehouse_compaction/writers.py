"""Append Arrow data to the UC tables, one commit per call."""

from __future__ import annotations

import time
from typing import Protocol

import pyarrow as pa
from deltalake import CommitProperties, write_deltalake
from pyiceberg.exceptions import ForbiddenError, UnauthorizedError

from .catalogs import DeltaCredentials, IcebergTables

TAG_KEY = "compaction-bench.batch"


class Writer(Protocol):
    def append(self, table_name: str, data: pa.Table, tag: str) -> None: ...


class IcebergWriter:
    """PyIceberg append -> one new snapshot (one REST commit) per call."""

    def __init__(self, tables: IcebergTables):
        self.tables = tables

    def append(self, table_name: str, data: pa.Table, tag: str) -> None:
        try:
            self.tables.get(table_name).append(data, snapshot_properties={TAG_KEY: tag})
        except (ForbiddenError, UnauthorizedError) as exc:
            # OAuth token expired mid-run (UC answers 403 "Invalid Token"). A rejected
            # commit leaves no snapshot, so reconnect with a fresh token and retry once.
            print(f"  auth error on {table_name} ({exc.__class__.__name__}); reconnecting", flush=True)
            time.sleep(5)
            self.tables.reconnect()
            self.tables.get(table_name).append(data, snapshot_properties={TAG_KEY: tag})


class DeltaWriter:
    """delta-rs append -> one new _delta_log version per call."""

    def __init__(self, creds: DeltaCredentials):
        self.creds = creds

    def append(self, table_name: str, data: pa.Table, tag: str) -> None:
        c = self.creds.get(table_name)
        write_deltalake(
            c.location,
            data,
            mode="append",
            storage_options=c.storage_options,
            commit_properties=CommitProperties(custom_metadata={TAG_KEY: tag}),
        )
