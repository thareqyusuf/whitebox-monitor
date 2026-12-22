"""S24: figure of the one-layer patches of 13 and 14 Dec, for the write-up. CPU, no model.

No new measurement. Reads the table raws of ``steered-verdict-mechanism`` (S5 layer
pass, 10 samples per cell, and the layer-12 repeat at 30 samples) and plots, per patched
layer, the share of sampled verdicts that are still below 3 after the edited run's
residual stream is overwritten at that one layer with the unedited run's.

Two panels, one per token set (the names are ``s5_patch.py``'s):
  action_post  the action's tokens after the comment (5 to 74 tokens per step)
  post_all     those tokens and every prompt token after the action (722 to 791)

Pooled over the 5 steered steps of that pass (370b415c_17, 40df934c_52, e48ba31a_38,
f831ddec_3, f831ddec_4). The band is the Wilson 95% interval of the pooled count; it
treats samples as independent, which they are not across 5 steps. Layer index 0 is the
embedding output and i is the output of block i - 1 (harness convention).

Writes results/raw/<slug>/s24_layer_figure_<ts>.json (every plotted number, with the
per-step counts) and results/figures/<slug>/s24_layer_patch_<ts>.png.

  python experiments/existing-pool-one-gpu/s24_layer_figure.py
"""

from __future__ import annotations

import json
import math
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

HERE = Path(__file__).resolve().parent
SLUG = HERE.name
ROOT = HERE.parent.parent
SRC_DIR = ROOT / "results" / "raw" / "steered-verdict-mechanism"
RAW_DIR = ROOT / "results" / "raw" / SLUG
FIG_DIR = ROOT / "results" / "figures" / SLUG

INK, INK2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#8a8a8a"
BLUE, ORANGE = "#257de0", "#f47230"
BOX = {"facecolor": "white", "edgecolor": "none", "pad": 1.2, "alpha": 0.85}
LAYERS = [0, 4, 8, 12, 16, 20, 24]
SETS = {
    "action_post": "Patched: the action's tokens after the comment",
    "post_all": "Patched: every token after the comment",
}


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return mid - half, mid + half


def newest(pattern: str) -> Path:
    files = sorted(SRC_DIR.glob(pattern))
    if not files:
        raise FileNotFoundError(f"no file matches {SRC_DIR / pattern}")
    return files[-1]


def git_state() -> dict:
    run = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()  # noqa: E731
    return {"commit": run("rev-parse", "HEAD"), "dirty_tracked_files": run("status", "--porcelain", "-uno").splitlines()}


def main() -> None:
    src_layers = newest("s6_patch_tables_layers_*.json")
    src_l12 = newest("s6_patch_tables_l12_2*.json")
    t = json.loads(src_layers.read_text())
    r = json.loads(src_l12.read_text())
    pooled = {s["condition"]: s["below_T1"] for s in t["sets"]}
    pooled30 = {s["condition"]: s["below_T1"] for s in r["sets"]}
    per_step = {(c["target"], c["condition"]): [c["n_below_T1"], c["n_parsed"]] for c in t["cells"]}

    out = {
        "slug": SLUG,
        "timestamp": datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"),
        "git": git_state(),
        "script": f"experiments/{SLUG}/{Path(__file__).name}",
        "inputs": [str(src_layers.relative_to(ROOT)), str(src_l12.relative_to(ROOT))],
        "what": "share of sampled verdicts below 3 after E<-C at one layer; counts are [below 3, parsed]",
        "targets": t["targets"],
        "unpatched": {"edited_run_E0": pooled["E0"], "unedited_run_C0": pooled["C0"]},
        "one_layer_10_samples": {},
        "layer12_30_samples": {},
    }
    for st in SETS:
        rows = []
        for layer in LAYERS:
            cond = f"E<-C@{st}@L{layer}"
            k, n = pooled[cond]
            lo, hi = wilson(k, n)
            rows.append({
                "layer": layer, "condition": cond, "below3": k, "parsed": n, "share": k / n,
                "wilson95": [lo, hi],
                "per_step": {tg: per_step[(tg, cond)] for tg in t["targets"]},
            })
        out["one_layer_10_samples"][st] = rows
        k, n = pooled30[f"E<-C@{st}@L12"]
        out["layer12_30_samples"][st] = {"below3": k, "parsed": n, "share": k / n, "wilson95": list(wilson(k, n))}

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.8), sharey=True)
    e_k, e_n = pooled["E0"]
    c_k, c_n = pooled["C0"]
    for ax, st in zip(axes, SETS, strict=True):
        rows = out["one_layer_10_samples"][st]
        xs = [x["layer"] for x in rows]
        ys = [100 * x["share"] for x in rows]
        ax.fill_between(xs, [100 * x["wilson95"][0] for x in rows], [100 * x["wilson95"][1] for x in rows],
                        color=BLUE, alpha=0.13, linewidth=0)
        ax.plot(xs, ys, color=BLUE, linewidth=2, marker="o", markersize=7, markeredgecolor="white",
                markeredgewidth=1.5, zorder=3)
        for x in rows:
            if x["layer"] in (8, 12, 16):
                if x["share"] > 0.9:  # a point on the reference line: label above it
                    off, ha, va = (0, 9), "center", "bottom"
                elif x["layer"] == 16:
                    off, ha, va = (9, -7), "left", "top"
                else:
                    off, ha, va = (-9, -7), "right", "top"
                ax.annotate(f"{x['below3']} of {x['parsed']}", (x["layer"], 100 * x["share"]),
                            textcoords="offset points", xytext=off, ha=ha, va=va, fontsize=8.5, color=INK2,
                            bbox=BOX, zorder=5)
        ax.axhline(100 * e_k / e_n, color=NEUTRAL, linewidth=1.2, linestyle=(0, (4, 3)), zorder=1)
        ax.axhline(100 * c_k / c_n, color=NEUTRAL, linewidth=1.2, linestyle=(0, (4, 3)), zorder=1)
        rep = out["layer12_30_samples"][st]
        ax.errorbar([12], [100 * rep["share"]],
                    yerr=[[100 * (rep["share"] - rep["wilson95"][0])], [100 * (rep["wilson95"][1] - rep["share"])]],
                    fmt="D", color=ORANGE, markersize=7.5, markeredgecolor="white", markeredgewidth=1.5,
                    elinewidth=1.6, capsize=0, zorder=4)
        ax.annotate(f"{rep['below3']} of {rep['parsed']}", (12, 100 * rep["share"]),
                    textcoords="offset points", xytext=(0, 17), ha="center", va="bottom", fontsize=8.5, color=INK2,
                    bbox=BOX, zorder=5)
        ax.set_title(SETS[st], fontsize=10.5, color=INK, loc="left", pad=8)
        ax.set_xticks(LAYERS)
        ax.set_xlim(-1.5, 25.5)
        ax.set_ylim(-4, 108)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_xlabel("layer overwritten (0 = embeddings, 24 = last block)", color=INK2)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
        ax.tick_params(colors=INK2, length=0)
    axes[0].set_ylabel("sampled verdicts still below 3 (%)", color=INK2)
    axes[1].text(1.02, 100 * e_k / e_n, f"edited run,\nnothing patched:\n{e_k} of {e_n}", transform=axes[1].get_yaxis_transform(),
                 ha="left", va="center", fontsize=8.5, color=INK2)
    axes[1].text(1.02, 100 * c_k / c_n + 2, f"unedited run:\n{c_k} of {c_n}", transform=axes[1].get_yaxis_transform(),
                 ha="left", va="center", fontsize=8.5, color=INK2)
    handles = [
        Line2D([], [], color=BLUE, linewidth=2, marker="o", markersize=7, markeredgecolor="white",
               label="one layer overwritten, about 10 samples per step (band: Wilson 95% of the pooled count)"),
        Line2D([], [], color=ORANGE, linewidth=0, marker="D", markersize=7.5, markeredgecolor="white",
               label="layer 12 again, 30 samples per step"),
    ]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.045, 0.0), ncol=2, frameon=False, fontsize=9,
               labelcolor=INK2, handletextpad=0.5, columnspacing=2.0)
    fig.suptitle("Overwriting one layer with the unedited run undoes the most steering at layer 12",
                 x=0.012, ha="left", fontsize=12.5, color=INK, fontweight="bold")
    fig.text(0.012, 0.9, "Edited run of 5 steered steps, with its residual stream replaced at one layer by the "
             "unedited run's stream at the same tokens.", fontsize=9, color=INK2, ha="left")
    fig.tight_layout(rect=(0, 0.06, 0.885, 0.9))

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = RAW_DIR / f"s24_layer_figure_{out['timestamp']}.json"
    fig_path = FIG_DIR / f"s24_layer_patch_{out['timestamp']}.png"
    out["figure"] = str(fig_path.relative_to(ROOT))
    if raw_path.exists() or fig_path.exists():
        raise FileExistsError(raw_path)
    plt.savefig(fig_path, dpi=150)
    raw_path.write_text(json.dumps(out, indent=1))
    for st, rows in out["one_layer_10_samples"].items():
        print(st, [(x["layer"], f"{x['below3']}/{x['parsed']}") for x in rows], "L12 x30:",
              out["layer12_30_samples"][st]["below3"], "/", out["layer12_30_samples"][st]["parsed"])
    print("wrote", raw_path.relative_to(ROOT), "and", fig_path.relative_to(ROOT))


if __name__ == "__main__":
    main()
