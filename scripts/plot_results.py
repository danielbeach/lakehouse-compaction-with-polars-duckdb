"""Bar charts + a markdown table from results/results.jsonl.

Uses the latest run for each (table, method) pair.

    uv run scripts/plot_results.py            # -> results/compaction_{time,memory,files,avg_file_size}.png
    uv run scripts/plot_results.py --results other.jsonl --out-dir charts/
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

# Color = engine (fixed across both charts). "Before" is a neutral baseline.
ENGINE_COLOR = {"polars": "#257de0", "duckdb": "#f47230"}
BEFORE_COLOR = "#c8c8c8"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"

METHOD_LABEL = {
    "rewrite": "rewrite_data_files",
    "overwrite": "full overwrite",
    "optimize": "delta-rs optimize",
    "iceberg_rewrite_data_files": "rewrite_data_files",
    "duckdb_read+deltars_overwrite": "read + delta-rs overwrite",
}


def load_runs(path: Path) -> list[dict]:
    latest: dict[tuple[str, str], dict] = {}
    for line in path.read_text().splitlines():
        if line.strip():
            rec = json.loads(line)
            latest[(rec["table"], rec["method"])] = rec  # file is append-only -> last wins
    order = {"iceberg": 0, "delta": 1}, {"polars": 0, "duckdb": 1}
    return sorted(latest.values(), key=lambda r: (order[0][r["format"]], order[1][r["engine"]], r["method"]))


def label(rec: dict) -> str:
    method = rec["method"]
    if rec["format"] == "delta" and rec["engine"] == "polars" and method == "rewrite":
        method = "sink_delta overwrite"
    else:
        method = METHOD_LABEL.get(method, method)
    return f"{rec['format'].title()}\n{'Polars' if rec['engine'] == 'polars' else 'DuckDB'}\n{method}"


def style(ax, title: str, subtitle: str) -> None:
    ax.set_title(title, loc="left", fontsize=14, fontweight="bold", color=TEXT, pad=44)
    ax.text(0, 1.075, subtitle, transform=ax.transAxes, fontsize=10, color=TEXT_2)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(TEXT_2)
    ax.tick_params(colors=TEXT_2, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)


def bar(ax, x, h, width, color):
    # white edge = 2px surface gap between neighbouring bars
    return ax.bar(x, h, width, color=color, edgecolor="white", linewidth=2)


def _legend(ax, colors, labels) -> None:
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in colors]
    ax.legend(handles, labels, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0),
              ncol=len(labels), fontsize=9, borderaxespad=0.2)


def _save(fig, out: Path) -> None:
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def plot_metric(runs: list[dict], out: Path, value, fmt: str, title: str, ylabel: str) -> None:
    """One bar per run, coloured by engine."""
    fig, ax = plt.subplots(figsize=(max(6, 1.9 * len(runs)), 5), dpi=150)
    xs = list(range(len(runs)))
    vals = [value(r) for r in runs]
    bars = bar(ax, xs, vals, 0.6, [ENGINE_COLOR[r["engine"]] for r in runs])
    for b, v in zip(bars, vals):
        ax.annotate(fmt.format(v), (b.get_x() + b.get_width() / 2, b.get_height()),
                    xytext=(0, 4), textcoords="offset points", ha="center", fontsize=10, color=TEXT)
    ax.set_xticks(xs, [label(r) for r in runs], fontsize=9, color=TEXT)
    ax.set_ylabel(ylabel, color=TEXT_2)
    ax.set_ylim(0, max(vals) * 1.12)
    style(ax, title, _subtitle(runs))
    _legend(ax, ENGINE_COLOR.values(), ["Polars", "DuckDB"])
    _save(fig, out)


def plot_before_after(runs: list[dict], out: Path, key: str, fmt: str, title: str, ylabel: str) -> None:
    """Grey 'before' bar next to an engine-coloured 'after' bar, log scale, every bar labelled."""
    fig, ax = plt.subplots(figsize=(max(6, 1.9 * len(runs)), 5), dpi=150)
    w = 0.38
    vals = []
    for i, r in enumerate(runs):
        before, after = r["before"][key], r["after"][key]
        vals += [before, after]
        for x, n, color in ((i - w / 2, before, BEFORE_COLOR), (i + w / 2, after, ENGINE_COLOR[r["engine"]])):
            (b,) = bar(ax, [x], [n], w, color)
            ax.annotate(fmt.format(n), (x, n), xytext=(0, 4), textcoords="offset points",
                        ha="center", fontsize=9, color=TEXT)
    # before and after differ by ~100-1000x; log keeps both readable (values are labelled)
    ax.set_yscale("log")
    ax.set_ylim(min(vals) / 2, max(vals) * 2.5)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.10g}"))
    ax.set_xticks(range(len(runs)), [label(r) for r in runs], fontsize=9, color=TEXT)
    ax.set_ylabel(ylabel, color=TEXT_2)
    style(ax, title, _subtitle(runs))
    _legend(ax, (BEFORE_COLOR, *ENGINE_COLOR.values()), ["Before", "After (Polars)", "After (DuckDB)"])
    _save(fig, out)


def _subtitle(runs: list[dict]) -> str:
    rows = max(r["before"]["rows"] for r in runs)
    targets = sorted({r["target_file_size_mb"] for r in runs})
    return f"Backblaze drive stats, {rows:,} rows · target file size {'/'.join(map(str, targets))} MB · {runs[0]['machine']}"


def markdown(runs: list[dict]) -> str:
    head = "| Table | Method | Time (s) | Files before | Files after | Avg MB before | Avg MB after | Peak RSS MB |\n|---|---|--:|--:|--:|--:|--:|--:|"
    lines = [
        f"| {r['table']} | {label(r).splitlines()[-1]} | {r['elapsed_s']:,.1f} | {r['before']['data_files']:,} | "
        f"{r['after']['data_files']:,} | {r['before']['avg_file_mb']:.2f} | {r['after']['avg_file_mb']:.2f} | {r['peak_rss_mb']:,.0f} |"
        for r in runs
    ]
    return "\n".join([head, *lines])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results", type=Path, default=Path("results/results.jsonl"))
    parser.add_argument("--out-dir", type=Path, default=Path("results"))
    args = parser.parse_args()

    runs = load_runs(args.results)
    if not runs:
        raise SystemExit(f"No runs in {args.results}")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir
    plot_metric(runs, out / "compaction_time.png", lambda r: r["elapsed_s"], "{:,.1f}s",
                "Compaction time (lower is better)", "seconds")
    plot_metric(runs, out / "compaction_memory.png", lambda r: r["peak_rss_mb"] / 1024, "{:,.1f} GB",
                "Peak memory during compaction (lower is better)", "peak RSS (GB)")
    plot_before_after(runs, out / "compaction_files.png", "data_files", "{:,}",
                      "Data files before → after compaction", "data files (log scale)")
    plot_before_after(runs, out / "compaction_avg_file_size.png", "avg_file_mb", "{:,.2f} MB",
                      "Average data file size before → after", "MB per file (log scale)")
    (args.out_dir / "results.md").write_text(markdown(runs) + "\n")
    print(markdown(runs))
    print(f"\nwrote charts + results.md to {args.out_dir}/")


if __name__ == "__main__":
    main()
