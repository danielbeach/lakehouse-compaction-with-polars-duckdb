"""Thin wrapper over the Databricks SDK: auth tokens, SQL execution, vended credentials."""

from __future__ import annotations

import time
from dataclasses import dataclass

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.catalog import TableOperation
from databricks.sdk.service.sql import StatementState

from .config import Settings


@dataclass
class VendedDeltaCredentials:
    location: str  # s3://... table root, as registered in Unity Catalog
    storage_options: dict[str, str]  # delta-rs / object_store keys
    expires_at: float  # epoch seconds


class Databricks:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.w = WorkspaceClient(profile=settings.profile)

    # ---- auth -------------------------------------------------------------------------

    @property
    def host(self) -> str:
        return self.w.config.host.rstrip("/")

    def token(self) -> str:
        """Bearer token for REST calls. Works for PATs and OAuth (SDK refreshes OAuth)."""
        header = self.w.config.authenticate()["Authorization"]
        return header.removeprefix("Bearer ")

    def current_user(self) -> str:
        return self.w.current_user.me().user_name

    @property
    def iceberg_rest_uri(self) -> str:
        return f"{self.host}/api/2.1/unity-catalog/iceberg-rest"

    # ---- SQL --------------------------------------------------------------------------

    def warehouse_id(self) -> str:
        if self.settings.warehouse_id:
            return self.settings.warehouse_id
        warehouses = list(self.w.warehouses.list())
        if not warehouses:
            raise SystemExit("No SQL warehouse found; set DATABRICKS_WAREHOUSE_ID")
        serverless = [w for w in warehouses if w.enable_serverless_compute]
        return (serverless or warehouses)[0].id

    def sql(self, statement: str) -> list[dict]:
        """Run one statement on the SQL warehouse; return rows as dicts (raises on failure)."""
        resp = self.w.statement_execution.execute_statement(
            statement=statement, warehouse_id=self.warehouse_id(), wait_timeout="50s"
        )
        while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
            time.sleep(2)
            resp = self.w.statement_execution.get_statement(resp.statement_id)
        if resp.status.state != StatementState.SUCCEEDED:
            err = resp.status.error.message if resp.status.error else resp.status.state
            raise RuntimeError(f"SQL failed: {err}\n---\n{statement}")
        if not (resp.result and resp.result.data_array):
            return []
        columns = [c.name for c in resp.manifest.schema.columns]
        return [dict(zip(columns, row)) for row in resp.result.data_array]

    # ---- vended credentials for external Delta tables --------------------------------

    def delta_credentials(self, full_name: str) -> VendedDeltaCredentials:
        """Short-lived READ_WRITE S3 creds for one UC table (needs EXTERNAL USE SCHEMA)."""
        table = self.w.tables.get(full_name)
        creds = self.w.temporary_table_credentials.generate_temporary_table_credentials(
            table_id=table.table_id, operation=TableOperation.READ_WRITE
        )
        aws = creds.aws_temp_credentials
        if aws is None:
            raise RuntimeError(f"No AWS credentials vended for {full_name}")
        return VendedDeltaCredentials(
            location=table.storage_location.rstrip("/"),
            storage_options={
                "AWS_ACCESS_KEY_ID": aws.access_key_id,
                "AWS_SECRET_ACCESS_KEY": aws.secret_access_key,
                "AWS_SESSION_TOKEN": aws.session_token,
                "AWS_REGION": self.settings.aws_region,
                # Exactly one writer per table in this benchmark, so no commit lock needed.
                "AWS_S3_ALLOW_UNSAFE_RENAME": "true",
            },
            expires_at=creds.expiration_time / 1000,
        )
