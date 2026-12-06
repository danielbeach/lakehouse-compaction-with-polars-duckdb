"""Render the Polars vs DuckDB capability matrix (Iceberg + Delta on Unity Catalog) as a PNG.

Status as of Dec 2026: Polars 2.2.0, DuckDB 2.0.1, PyIceberg 0.12.0, deltalake 1.7.0.

    uv run scripts/plot_support_matrix.py   # -> results/support_matrix.png
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

YES, PART, NO, NA = "✓", "◐", "✗", "–"
MARK_COLOR = {YES: "#008a17", PART: "#a86b00", NO: "#c62828", NA: "#9c9c9c"}
TEXT, TEXT_2, RULE, BAND = "#191919", "#666666", "#d9d9d9", "#f6f6f6"

COLUMNS = ["Polars · Iceberg", "DuckDB · Iceberg", "Polars · Delta", "DuckDB · Delta"]

# (capability, [(mark, note) per column]); * = exercised in this benchmark
ROWS: list[tuple[str, list[tuple[str, str]]]] = [
    ("Read table *", [
        (YES, "scan_iceberg"), (YES, "ATTACH iceberg REST"),
        (YES, "scan_delta"), (YES, "delta_scan"),
    ]),
    ("Append", [
        (YES, "write_iceberg / sink_iceberg"), (YES, "INSERT INTO"),
        (YES, "write_delta / sink_delta"), (YES, "INSERT INTO (append only)"),
    ]),
    ("Overwrite table *", [
        (YES, "sink_iceberg(mode='overwrite')"), (NO, "no INSERT OVERWRITE / TRUNCATE"),
        (YES, "sink_delta(mode='overwrite')"), (NO, "cannot overwrite"),
    ]),
    ("UPDATE / DELETE / MERGE", [
        (PART, "overwrite_filter; MERGE via PyIceberg"), (PART, "yes, but merge-on-read deletes"),
        (YES, "write_delta(mode='merge')"), (NO, "not supported"),
    ]),
    ("Native compaction (binpack) *", [
        (YES, "CALL rewrite_data_files (2.2+)"), (YES, "iceberg_rewrite_data_files (2.0+)"),
        (NO, "none; delta-rs optimize.compact"), (NO, "none; DuckDB reads, delta-rs writes"),
    ]),
    ("Sort / Z-order compaction", [
        (NO, "binpack only"), (NO, "binpack only"),
        (PART, "delta-rs optimize.z_order"), (NO, "not supported"),
    ]),
    ("Compaction commit type *", [
        (NA, "REPLACE snapshot"), (NA, "REPLACE snapshot"),
        (NA, "WRITE (overwrite)"), (NA, "WRITE (overwrite)"),
    ]),
    ("Expire snapshots / VACUUM", [
        (NO, "not in Polars; UC owns expiry"), (PART, "iceberg_expire_snapshots; UC forbids"),
        (PART, "delta-rs vacuum (not Polars)"), (NO, "not supported"),
    ]),
    ("Iceberg v3 tables", [
        (NO, "rewrite / overwrite reject v3"), (PART, "rewrite: nightly only"),
        (NA, "n/a"), (NA, "n/a"),
    ]),
    ("UC managed Delta compaction", [
        (NA, "n/a"), (NA, "n/a"),
        (NO, "blocked by Databricks"), (NO, "blocked (INSERT only)"),
    ]),
]  # fmt: skip


def main() -> None:
    first_w, col_w, row_h, head_h = 2.6, 2.75, 0.52, 0.6
    width = first_w + col_w * len(COLUMNS)
    height = head_h + row_h * len(ROWS) + 1.6
    fig = plt.figure(figsize=(width, height), dpi=150)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")

    ax.text(0.15, 0.38, "Polars vs DuckDB: what works on Iceberg and Delta (Unity Catalog)",
            fontsize=14, fontweight="bold", color=TEXT, va="center")
    top = 0.75
    for j, name in enumerate(COLUMNS):
        ax.text(first_w + col_w * j + 0.12, top + head_h / 2, name, fontsize=11, fontweight="bold",
                color=TEXT, va="center")
    ax.plot([0.1, width - 0.1], [top + head_h] * 2, color=TEXT_2, linewidth=1)

    for i, (capability, cells) in enumerate(ROWS):
        y = top + head_h + row_h * i
        if i % 2:
            ax.add_patch(plt.Rectangle((0.1, y), width - 0.2, row_h, color=BAND, zorder=0))
        ax.text(0.15, y + row_h / 2, capability, fontsize=10, color=TEXT, va="center")
        for j, (mark, note) in enumerate(cells):
            x = first_w + col_w * j + 0.12
            ax.text(x, y + row_h / 2, mark, fontsize=13, color=MARK_COLOR[mark], va="center", fontweight="bold")
            ax.text(x + 0.28, y + row_h / 2, note, fontsize=8.5, color=TEXT, va="center")
    bottom = top + head_h + row_h * len(ROWS)
    ax.plot([0.1, width - 0.1], [bottom] * 2, color=RULE, linewidth=1)
    ax.text(0.15, bottom + 0.3,
            f"{YES} supported   {PART} partial / via another library / blocked by the catalog   {NO} not supported   {NA} n/a",
            fontsize=9, color=TEXT_2, va="center")
    ax.text(0.15, bottom + 0.6,
            "* exercised in this benchmark. Everything else is from docs and source code (Polars 2.2.0, DuckDB 2.0.1, "
            "PyIceberg 0.12.0, deltalake 1.7.0, Dec 2026).",
            fontsize=8.5, color=TEXT_2, va="center")

    out = Path("results/support_matrix.png")
    out.parent.mkdir(exist_ok=True)
    fig.savefig(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
