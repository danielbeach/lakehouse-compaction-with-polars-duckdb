"""Settings (from environment / .env) and table naming."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

Format = Literal["iceberg", "delta"]
Engine = Literal["polars", "duckdb"]

FORMATS: tuple[Format, ...] = ("iceberg", "delta")
ENGINES: tuple[Engine, ...] = ("polars", "duckdb")
TABLE_PREFIX = "backblaze"


def table_name(fmt: Format, engine: Engine) -> str:
    """e.g. backblaze_iceberg_polars -- the engine suffix says which tool compacts it."""
    return f"{TABLE_PREFIX}_{fmt}_{engine}"


def _required(key: str) -> str:
    value = os.environ.get(key, "").strip()
    if not value:
        raise SystemExit(f"Missing required setting {key} (see .env.example)")
    return value


@dataclass(frozen=True)
class Settings:
    profile: str | None
    catalog: str
    schema: str
    delta_root: str
    aws_region: str
    warehouse_id: str | None
    data_dir: Path

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            profile=os.environ.get("DATABRICKS_CONFIG_PROFILE") or None,
            catalog=_required("UC_CATALOG"),
            schema=_required("UC_SCHEMA"),
            delta_root=_required("DELTA_ROOT").rstrip("/"),
            aws_region=_required("AWS_REGION"),
            warehouse_id=os.environ.get("DATABRICKS_WAREHOUSE_ID") or None,
            data_dir=Path(os.environ.get("DATA_DIR", "./data")).expanduser(),
        )

    def full_name(self, fmt: Format, engine: Engine) -> str:
        return f"{self.catalog}.{self.schema}.{table_name(fmt, engine)}"

    def delta_location(self, engine: Engine) -> str:
        return f"{self.delta_root}/{table_name('delta', engine)}"
