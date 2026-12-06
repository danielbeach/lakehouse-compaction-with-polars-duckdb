"""Shared harness for the four compaction scripts: stats before/after, timing, results log."""

from __future__ import annotations

import json
import platform
import resource
import sys
import time
from collections.abc import Callable
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Any

from .config import Engine, Format, table_name
from .stats import TableStats

RESULTS_FILE = Path("results/results.jsonl")
MB = 1024 * 1024


def peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / MB if sys.platform == "darwin" else rss / 1024  # bytes on macOS, KiB on Linux


def run_compaction(
    *,
    fmt: Format,
    engine: Engine,
    method: str,
    target_file_size_mb: int,
    stats: Callable[[], TableStats],
    compact: Callable[[], Any],
) -> dict:
    name = table_name(fmt, engine)
    print(f"\n=== {name}: {engine} / {method} (target {target_file_size_mb} MB) ===")

    before = stats()
    print(f"before  {before}")

    started = time.perf_counter()
    detail = compact()
    elapsed = time.perf_counter() - started

    after = stats()
    print(f"after   {after}")
    print(f"elapsed {elapsed:,.1f}s   peak RSS {peak_rss_mb():,.0f} MB")
    if detail is not None:
        print(f"engine output: {detail}")

    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "table": name,
        "format": fmt,
        "engine": engine,
        "method": method,
        "target_file_size_mb": target_file_size_mb,
        "elapsed_s": round(elapsed, 2),
        "peak_rss_mb": round(peak_rss_mb(), 1),
        "before": before.as_dict(),
        "after": after.as_dict(),
        "engine_output": detail,
        "versions": {p: version(p) for p in ("polars", "duckdb", "pyiceberg", "deltalake")},
        "machine": f"{platform.system()} {platform.machine()} py{platform.python_version()}",
    }
    RESULTS_FILE.parent.mkdir(exist_ok=True)
    with RESULTS_FILE.open("a") as f:
        f.write(json.dumps(record, default=str) + "\n")

    if before.rows != after.rows:
        raise SystemExit(f"ROW COUNT CHANGED: {before.rows:,} -> {after.rows:,}")
    return record
