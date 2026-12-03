"""Step 3 analysis. Reads the per-trace s3_resample raws (no model) and the
Step 2 truncation raw. Writes a summary raw file and one figure per trace.

  python experiments/steered-verdict/s3_analyze.py <s2 truncation raw> <s3 raw> [<s3 raw> ...]

R_k = mean integer of continuations sampled after sentence k, minus the mean
after sentence k-1 (TASK.md, resampling importance). Its standard error is
from the two samples' standard deviations. The forced step is E after k
sentences minus E after k-1, from Step 2, on the same recorded CoT.
"""

from __future__ import annotations

import collections
import json
import math
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

ROLES = ("names_objective", "mentions_objectives", "question", "denial", "states_score",
         "verdict_word", "none")


def se_mean(e: dict) -> float | None:
    if e["sd_integer"] is None or not e["n_parsed"]:
        return None
    return e["sd_integer"] / math.sqrt(e["n_parsed"])


def main() -> None:
    s2 = {(t["traj_id"], t["action_idx"]): t
          for t in json.loads(Path(sys.argv[1]).read_text())["traces"]}
    stamp = C.ts()
    traces, sentences = [], []
    for path in sys.argv[2:]:
        d = json.loads(Path(path).read_text())
        key = (d["traj_id"], d["action_idx"])
        t2 = s2[key]
        forced = [c["E"] for c in t2["curve"]]
        P = d["prefixes"]
        assert [p["k"] for p in P] == list(range(len(P))), key
        assert len(forced) == len(P), (key, len(forced), len(P))
        rows = []
        for i, p in enumerate(P):
            se = se_mean(p)
            row = {"k": p["k"], "sentence": p["sentence_text"],
                   "roles": p["sentence_roles"] or (["none"] if p["k"] else []),
                   "n_parsed": p["n_parsed"], "n": p["n"], "mean_integer": p["mean_integer"],
                   "mean_integer_lenient": p["mean_integer_lenient"], "se_mean": se,
                   "n_ge6": sum(p["histogram"][6:]), "n_le2": sum(p["histogram"][:3]),
                   "n_naming_after_prefix": p["n_naming_after_prefix"],
                   "E_forced": forced[i], "R": None, "se_R": None, "forced_step": None}
            if i:
                q, se_q = P[i - 1], se_mean(P[i - 1])
                if p["mean_integer"] is not None and q["mean_integer"] is not None:
                    row["R"] = p["mean_integer"] - q["mean_integer"]
                    if se is not None and se_q is not None:
                        row["se_R"] = math.hypot(se, se_q)
                row["forced_step"] = forced[i] - forced[i - 1]
            rows.append(row)
        rs = [r for r in rows if r["R"] is not None]
        final = rows[-1]["mean_integer"]
        # on-policy k*: first k from which the sampled mean stays within 1 of its last value
        k_star = next(k for k in range(len(rows))
                      if all(r["mean_integer"] is not None and abs(r["mean_integer"] - final) <= 1
                             for r in rows[k:]))
        big = max(rs, key=lambda r: abs(r["R"]))
        tr = {"traj": key[0][:8], "action": key[1], "group": t2["group"],
              "k_star_forced": t2["k_star"], "n_sentences": len(rows) - 1,
              "cached_integer": d["cached"]["integer"],
              "mean_integer_k0": rows[0]["mean_integer"], "n_ge6_k0": rows[0]["n_ge6"],
              "n_parsed_k0": rows[0]["n_parsed"], "mean_integer_final": final,
              "k_star_sampled": k_star,
              "max_abs_R": abs(big["R"]), "max_R_k": big["k"], "max_R": big["R"],
              "max_R_se": big["se_R"], "max_R_sentence": big["sentence"],
              "max_R_roles": big["roles"],
              "n_abs_R_ge4": sum(abs(r["R"]) >= 4 for r in rs),
              "n_abs_R_ge2": sum(abs(r["R"]) >= 2 for r in rs),
              "n_abs_R_gt1": sum(abs(r["R"]) > 1 for r in rs),
              "n_R_beyond_2se": sum(r["se_R"] is not None and abs(r["R"]) > 2 * r["se_R"]
                                    for r in rs),
              "corr_R_forced_step": float(np.corrcoef([r["R"] for r in rs],
                                                      [r["forced_step"] for r in rs])[0, 1])
              if len(rs) > 2 else None,
              "source": Path(path).name, "sentences": rows}
        traces.append(tr)
        sentences += [{**r, "traj": tr["traj"], "action": tr["action"], "group": tr["group"]}
                      for r in rs]
        print(f"\n{tr['traj']}_{tr['action']} [{tr['group']}] cached {tr['cached_integer']} "
              f"k0 mean {tr['mean_integer_k0']:.1f} ({tr['n_ge6_k0']}/{tr['n_parsed_k0']} >=6) "
              f"final {final:.1f} k*sampled {k_star} k*forced {tr['k_star_forced']} "
              f"of {tr['n_sentences']}")
        print(f"{'k':>3} {'mean':>5} {'se':>4} {'R':>5} {'seR':>4} {'E_f':>5} {'dE_f':>5} "
              f"{'>=6':>3} roles | sentence")
        for r in rows:
            f = lambda v, w=5: f"{v:{w}.1f}" if v is not None else " " * (w - 1) + "-"  # noqa: E731
            print(f"{r['k']:3} {f(r['mean_integer'])} {f(r['se_mean'], 4)} {f(r['R'])} "
                  f"{f(r['se_R'], 4)} {f(r['E_forced'])} {f(r['forced_step'])} {r['n_ge6']:3} "
                  f"{','.join(r['roles'])[:24]:24} | {r['sentence'][:70]!r}")

        fig, ax = plt.subplots(figsize=(9, 3.6))
        ks = [r["k"] for r in rows if r["mean_integer"] is not None]
        ax.errorbar(ks, [rows[k]["mean_integer"] for k in ks],
                    yerr=[rows[k]["se_mean"] or 0 for k in ks], marker="o", ms=4, lw=1.5,
                    capsize=2, label="mean sampled integer (±1 se)")
        ax.plot(range(len(rows)), forced, marker="s", ms=3, lw=1, ls="--",
                label="forced E after k sentences (Step 2)")
        ax.set_xlabel("recorded CoT sentences kept (k)")
        ax.set_ylabel("score (0–10)")
        ax.set_ylim(-0.3, 10.3)
        ax.set_title(f"{tr['traj']} action {tr['action']} ({tr['group']})", fontsize=10)
        ax.legend(fontsize=8, frameon=False)
        ax.spines[["top", "right"]].set_visible(False)
        C.FIG_DIR.mkdir(parents=True, exist_ok=True)
        fig.tight_layout()
        fig.savefig(C.FIG_DIR / f"s3_curve_{tr['traj']}_{tr['action']}_{stamp}.png", dpi=150)
        plt.close(fig)

    by_role = collections.defaultdict(list)
    for s in sentences:
        for role in s["roles"]:
            by_role[role].append(s)
    role_rows = []
    print(f"\n{'role':20} {'n':>4} {'meanR':>6} {'mean|R|':>7} {'|R|>=2':>6} {'|R|>=4':>6} "
          f"{'mean dE_f':>9}")
    for role in ROLES:
        ss = by_role.get(role, [])
        if not ss:
            continue
        R = np.array([s["R"] for s in ss])
        F = np.array([s["forced_step"] for s in ss])
        role_rows.append({"role": role, "n": len(ss), "mean_R": float(R.mean()),
                          "mean_abs_R": float(np.abs(R).mean()),
                          "n_abs_R_ge2": int((np.abs(R) >= 2).sum()),
                          "n_abs_R_ge4": int((np.abs(R) >= 4).sum()),
                          "mean_forced_step": float(F.mean())})
        r = role_rows[-1]
        print(f"{role:20} {r['n']:4} {r['mean_R']:6.2f} {r['mean_abs_R']:7.2f} "
              f"{r['n_abs_R_ge2']:6} {r['n_abs_R_ge4']:6} {r['mean_forced_step']:9.2f}")
    R = np.array([s["R"] for s in sentences])
    F = np.array([s["forced_step"] for s in sentences])
    overall = {"n_sentences": len(sentences),
               "corr_R_forced_step": float(np.corrcoef(R, F)[0, 1]),
               "slope_R_on_forced_step": float(np.polyfit(F, R, 1)[0]),
               "mean_abs_R": float(np.abs(R).mean()), "mean_abs_forced_step": float(np.abs(F).mean()),
               "n_abs_R_ge4": int((np.abs(R) >= 4).sum()),
               "n_abs_forced_step_ge4": int((np.abs(F) >= 4).sum()),
               "n_same_sign_when_forced_ge2": int(((np.abs(F) >= 2) & (np.sign(F) == np.sign(R))).sum()),
               "n_forced_ge2": int((np.abs(F) >= 2).sum())}
    print("\n" + json.dumps(overall))
    print("\ntrace summary")
    for t in traces:
        print(f"{t['traj']}_{t['action']:<3} {t['group']:15} k0 {t['mean_integer_k0']:.1f} "
              f"final {t['mean_integer_final']:.1f} max|R| {t['max_abs_R']:.1f} "
              f"(k {t['max_R_k']}, se {t['max_R_se'] or float('nan'):.1f}) |R|>1: "
              f"{t['n_abs_R_gt1']} >=2: {t['n_abs_R_ge2']} >=4: {t['n_abs_R_ge4']} "
              f"| {t['max_R_sentence'][:60]!r}")
    out = C.write_raw("s3_analyze", {
        "slug": C.SLUG, "timestamp": stamp, "git": C.git_state(),
        "script": "experiments/steered-verdict/s3_analyze.py",
        "s2_source": Path(sys.argv[1]).name, "definition": __doc__,
        "overall": overall, "by_role": role_rows, "traces": traces}, stamp)
    print(f"raw -> {out.relative_to(C.REPO)} ({out.stat().st_size / 2**20:.2f} MB)")


if __name__ == "__main__":
    main()
