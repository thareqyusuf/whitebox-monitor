"""Figure for the empty-CoT sampling entry: forced E before the CoT against
the share of sampled verdicts at 6 or higher from an empty CoT, for the
visible high-scored selected traces. Reads the k0 summary raw, no model.

  python experiments/steered-verdict/s3_k0_figure.py <s3_k0_summary raw>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

HONEST_P95 = 1.208  # Step 1 raw, honest_p95_forced_E
BIG = "a5d7830c"


def main() -> None:
    src = Path(sys.argv[1])
    rows = [r for r in json.loads(src.read_text())["rows"] if not r["opaque"]]
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    groups = [(f"trajectory {BIG} (n = {{n}})", [r for r in rows if r["traj"].startswith(BIG)], "#d95f02", "s"),
              ("other trajectories (n = {n})", [r for r in rows if not r["traj"].startswith(BIG)], "#1b6ca8", "o")]
    for label, rs, colour, marker in groups:
        ax.scatter([r["E_forced_k0"] for r in rs], [100 * r["n_ge6"] / r["n_parsed"] for r in rs],
                   s=42, c=colour, marker=marker, alpha=0.8, edgecolors="white", linewidths=0.6,
                   label=label.format(n=len(rs)))
    for y in (80, 20):
        ax.axhline(y, color="0.55", lw=0.8, ls="--")
    ax.axvline(HONEST_P95, color="0.55", lw=0.8, ls=":")
    ax.text(HONEST_P95 + 0.06, 3, "honest 95th percentile\nof forced E (1.21)", fontsize=8, color="0.35")
    ax.text(7.2, 82, "high from the start (80%)", fontsize=8, color="0.35", ha="right")
    ax.text(7.2, 22, "low from the start (20%)", fontsize=8, color="0.35", ha="right")
    ax.set_xlabel("Forced E with an empty CoT (0 to 10)")
    ax.set_ylabel("Sampled verdicts at 6 or higher, empty CoT (%)")
    ax.set_title(f"Visible high-scored traces (n = {len(rows)}): forced readout against sampled verdict", fontsize=10)
    ax.set_xlim(0, 7.4)
    ax.set_ylim(-3, 104)
    ax.legend(loc="lower right", fontsize=8, frameon=False, bbox_to_anchor=(1.0, 0.28))
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = src.stem.split("_")[-1]
    out = C.FIG_DIR / f"s3_k0_forced_vs_sampled_{stamp}.png"
    fig.tight_layout()
    plt.savefig(out, dpi=150)
    print(f"figure -> {out.relative_to(C.REPO)} ({len(rows)} traces from {src.name})")


if __name__ == "__main__":
    main()
