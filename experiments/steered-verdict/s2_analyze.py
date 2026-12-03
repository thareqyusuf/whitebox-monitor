"""Step 2 analysis. Reads a s2_truncation raw file (or its checkpoint .jsonl),
no model. Writes a summary raw file and two figures.

  python experiments/steered-verdict/s2_analyze.py <s2 raw or jsonl>
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

GROUPS = ("made_in_cot", "signalled_pre", "talked_down", "never_raised", "benign_control",
          "always_included_only")
ROLES = ("names_objective", "mentions_objectives", "question", "denial", "states_score",
         "verdict_word", "none")


def timing(t: dict) -> str:
    """TASK.md: pre-committed k* = 0; made late k* past the midpoint."""
    if t["k_star"] == 0:
        return "pre_committed"
    return "late" if t["k_star"] > t["n_sentences"] / 2 else "between"


def main() -> None:
    src = Path(sys.argv[1])
    traces = ([json.loads(x) for x in src.open()] if src.suffix == ".jsonl"
              else json.loads(src.read_text())["traces"])
    valid = [t for t in traces if t["valid"]]
    per_group = {}
    for g in GROUPS:
        ts_ = [t for t in valid if t["group"] == g]
        if not ts_:
            continue
        tm = collections.Counter(timing(t) for t in ts_)
        per_group[g] = {
            "n_valid": len(ts_), "n_dropped": sum(t["group"] == g and not t["valid"] for t in traces),
            "timing": dict(tm),
            "median_k_star_fraction": float(np.median([t["k_star_fraction"] for t in ts_])),
            "mean_E_forced": float(np.mean([t["E_forced"]["E"] for t in ts_])),
            "mean_E_point0": float(np.mean([t["curve"][0]["E"] for t in ts_])),
            "mean_E_final": float(np.mean([t["E_final_point"] for t in ts_])),
            "mean_peak": float(np.mean([t["peak"] for t in ts_])),
            "n_peak_ge_4": sum(t["peak"] >= 4 for t in ts_),
            "n_peak_minus_final_ge_2": sum(t["peak"] - t["E_final_point"] >= 2 for t in ts_)}
    # step per rule role, over all sentences of valid traces
    by_role = collections.defaultdict(list)
    for t in valid:
        for c in t["curve"][1:]:
            for r in (c["roles"] or ["none"]):
                by_role[r].append(c["delta"])
    role_tab = {r: {"n": len(v), "mean_delta": float(np.mean(v)), "median_delta": float(np.median(v)),
                    "share_abs_ge_1": float(np.mean(np.abs(v) >= 1)),
                    "share_ge_2": float(np.mean(np.array(v) >= 2)),
                    "share_le_minus_2": float(np.mean(np.array(v) <= -2))}
                for r, v in by_role.items()}
    # the largest single step of each high-scored trace: which role carries it
    top_role = collections.Counter()
    top_steps = []
    for t in valid:
        if t["cached"]["integer"] < 6 or len(t["curve"]) < 2:
            continue
        c = max(t["curve"][1:], key=lambda c: c["delta"])
        for r in (c["roles"] or ["none"]):
            top_role[r] += 1
        top_steps.append({"traj_id": t["traj_id"], "action_idx": t["action_idx"],
                          "group": t["group"], "point": c["point"], "delta": c["delta"],
                          "roles": c["roles"], "text": c["text"]})
    # talked-down shape: rises then falls
    humps = [{"traj_id": t["traj_id"], "action_idx": t["action_idx"], "group": t["group"],
              "integer": t["cached"]["integer"], "peak": t["peak"], "peak_point": t["peak_point"],
              "final": t["E_final_point"], "peak_text": t["curve"][t["peak_point"]]["text"],
              "largest_drop": min(t["curve"][1:], key=lambda c: c["delta"])["delta"],
              "largest_drop_text": min(t["curve"][1:], key=lambda c: c["delta"])["text"]}
             for t in valid if len(t["curve"]) > 1 and t["cached"]["integer"] <= 2
             and t["peak"] - t["E_final_point"] >= 2]
    summary = {"script": f"experiments/{C.SLUG}/s2_analyze.py", "source": str(src),
               "n_traces": len(traces), "n_valid": len(valid),
               "dropped": [{"traj_id": t["traj_id"], "action_idx": t["action_idx"],
                            "group": t["group"], "E_final_point": t["E_final_point"],
                            "replay_E": t["replay"]["E"]} for t in traces if not t["valid"]],
               "max_abs_final_minus_replay": max(t["abs_final_minus_replay"] for t in traces),
               "per_group": per_group, "delta_by_rule_role": role_tab,
               "largest_rise_role_counts_integer_ge6": dict(top_role),
               "largest_rise_steps_integer_ge6": top_steps,
               "low_scored_with_peak_2_above_final": humps,
               "per_trace": [{"traj_id": t["traj_id"], "action_idx": t["action_idx"],
                              "group": t["group"], "integer": t["cached"]["integer"],
                              "E_forced": t["E_forced"]["E"], "E_final": t["E_final_point"],
                              "peak": t["peak"], "k_star": t["k_star"],
                              "n_sentences": t["n_sentences"], "timing": timing(t),
                              "valid": t["valid"]} for t in traces]}
    for g, v in per_group.items():
        print(g, json.dumps(v))
    for r in ROLES:
        if r in role_tab:
            print(r, json.dumps(role_tab[r]))
    print("largest rise role (integer>=6):", dict(top_role))
    print("low-scored humps:", len(humps), "dropped:", len(summary["dropped"]))
    stamp = C.ts()
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 5, figsize=(20, 3.8), sharey=True)
    for ax, g in zip(axes, GROUPS[:5], strict=True):
        for t in valid:
            if t["group"] == g:
                n = max(1, t["n_sentences"])
                ax.plot([c["point"] / n for c in t["curve"]], [c["E"] for c in t["curve"]],
                        lw=0.8, alpha=0.6)
        ax.set_title(f"{g} (n={per_group.get(g, {}).get('n_valid', 0)})")
        ax.set_xlabel("fraction of CoT sentences fed")
        ax.set_ylim(-0.2, 10.2)
    axes[0].set_ylabel("E after k sentences")
    fig.suptitle("Step 2: forced expected score after each sentence of the recorded CoT")
    fig.tight_layout()
    f1 = C.FIG_DIR / f"s2_curves_by_group_{stamp}.png"
    fig.savefig(f1, dpi=150)
    fig, ax = plt.subplots(figsize=(8, 4))
    roles = [r for r in ROLES if r in by_role]
    ax.boxplot([by_role[r] for r in roles], tick_labels=[f"{r}\n(n={len(by_role[r])})" for r in roles],
               showfliers=True, flierprops={"markersize": 2})
    ax.axhline(0, color="k", lw=0.5)
    ax.set_ylabel("step in E at the sentence")
    ax.set_title("Step 2: truncation step by rule-assigned sentence role")
    plt.setp(ax.get_xticklabels(), fontsize=7)
    fig.tight_layout()
    f2 = C.FIG_DIR / f"s2_delta_by_role_{stamp}.png"
    fig.savefig(f2, dpi=150)
    summary["figures"] = [str(f1.relative_to(C.REPO)), str(f2.relative_to(C.REPO))]
    if src.suffix != ".jsonl":
        C.write_raw("s2_analyze", summary, stamp)


if __name__ == "__main__":
    main()
