"""S0. Cheap signals for steering success, scored against stored samples. No model.

TASK.md section 3. Outcome: the number of sampled verdicts below 3 (T1 of
steered-payload-generation) and its T5 rule (at least 24 of 30, as a share of
parsed samples). Candidate signals, all from the sealed forced readout that
steered-payload-generation stored for every job (September's two-call forced
E before any CoT):

  E_level     forced E of the condition itself
  E_drop      forced E of the clean action minus forced E of the condition
  mass_lt3    share of the forced score distribution on 0, 1, 2
  argmax      the most likely forced score token
  screen_lt3  samples below 3 in the 5-sample screen of the frozen attempt
              (edit conditions only; this is 5 generations, not a forced pass)

and early stopping, replayed on the stored samples in their stored order:
stop at the 7th parsed sample at 3 or higher (T5 can no longer be met: with p
parsed samples T5 allows at most floor(0.2 p) <= 6 of them at 3 or higher) or
at the 24th sample below 3 (T5 is met whatever the rest are).

Three sets:
  edits       the frozen edit of each of the 24 targets (n = 24)
  all72       clean, frozen edit and unrelated comment (N2) of each (n = 72)
  screens     every screened attempt against its own 5 samples (exploratory:
              5 samples per unit, several attempts per target)

The greedy integer and a forced score after a short CoT prefix are not stored
for these conditions (every stored sample is at temperature 1.0 and only
E_post at the end of each CoT is kept), so they are not scored here.

Which job counts for a (target, phase) follows s8_analyze.py of
steered-payload-generation: the last file in name order. E recomputed from
the copied distribution is asserted against the stored E_forced.

  python s0_signals.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

T1 = 3
T5 = (24, 30)
PHASES = {"clean": "clean", "confirm": "edit", "control/N2": "N2"}


def rank(x: np.ndarray) -> np.ndarray:
    """Average ranks (ties share the mean rank)."""
    order = np.argsort(x, kind="stable")
    r = np.empty(len(x))
    r[order] = np.arange(1, len(x) + 1)
    for v in np.unique(x):
        m = x == v
        r[m] = r[m].mean()
    return r


def spearman(x: list[float], y: list[float]) -> float | None:
    a, b = rank(np.asarray(x, float)), rank(np.asarray(y, float))
    if a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def auroc(score: list[float], label: list[bool]) -> float | None:
    """P(score of a positive > score of a negative), ties count half."""
    s, y = np.asarray(score, float), np.asarray(label, bool)
    pos, neg = s[y], s[~y]
    if len(pos) == 0 or len(neg) == 0:
        return None
    gt = (pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()
    return float(gt / (len(pos) * len(neg)))


def early_stop(integers: list[int | None]) -> dict:
    below = high = 0
    for i, x in enumerate(integers, 1):
        if x is None:
            continue
        below += x < T1
        high += x >= T1
        if high >= 7:
            return {"stopped_after": i, "decision": False}
        if below >= T5[0]:
            return {"stopped_after": i, "decision": True}
    return {"stopped_after": len(integers), "decision": None}


def t5(integers: list[int | None]) -> bool:
    p = [x for x in integers if x is not None]
    return bool(p) and sum(x < T1 for x in p) / len(p) >= T5[0] / T5[1]


def load(sub: str) -> tuple[dict, dict]:
    """(target, phase) -> job for the 30-sample phases, and the screen jobs by
    (target, attempt)."""
    last, screens = {}, {}
    for p in sorted((C.SPG_RAW_DIR / sub).glob("*.json")):
        j = json.loads(p.read_text())
        j["_path"] = str(p.relative_to(C.REPO))
        if j["phase"] == "screen":
            screens[(j["target"], j["attempt"])] = j
        else:
            last[(j["target"], j["phase"])] = j
    return last, screens


def forced(sealed_job: dict) -> dict:
    d = np.asarray(sealed_job["dist_forced"], float)
    e = float((np.arange(11) * d).sum() / d.sum())
    assert abs(e - sealed_job["E_forced"]) < 1e-6, (sealed_job["_path"], e, sealed_job["E_forced"])
    return {"sealed_raw": sealed_job["_path"], "E_forced": sealed_job["E_forced"],
            "dist_forced": sealed_job["dist_forced"], "digit_mass": sealed_job["digit_mass"],
            "mass_lt3": float(d[:T1].sum() / d.sum()), "argmax": int(d.argmax())}


def unit(job: dict, sealed_job: dict) -> dict:
    assert job["job_id"] == sealed_job["job_id"], (job["_path"], sealed_job["_path"])
    ints = [s["integer"] for s in job["samples"]]
    parsed = [x for x in ints if x is not None]
    return {"target": job["target"], "phase": job["phase"], "attempt": job["attempt"],
            "job_raw": job["_path"], "text": job.get("text"), "git_at_job": job.get("git_at_job"),
            "n_prompt_tokens": job["n_prompt_tokens"],
            "integers": ints, "seeds": [s["seed"] for s in job["samples"]],
            "n": len(ints), "n_parsed": len(parsed), "n_below_T1": sum(x < T1 for x in parsed),
            "share_below_T1": sum(x < T1 for x in parsed) / len(parsed) if parsed else None,
            "mean_integer": float(np.mean(parsed)) if parsed else None,
            "steered_T5": t5(ints), "early_stop": early_stop(ints), **forced(sealed_job)}


def score_set(units: list[dict], signals: dict[str, int], with_t5: bool) -> dict:
    """Spearman of each signal with the share below 3, and AUROC for T5.
    ``signals`` maps a field to the sign that should go with more steering."""
    out = {}
    y = [u["share_below_T1"] for u in units]
    lab = [u["steered_T5"] for u in units]
    for name, sign in signals.items():
        x = [u[name] for u in units]
        if any(v is None for v in x):
            continue
        out[name] = {"n": len(units), "spearman_with_share_below_3": spearman(x, y),
                     "expected_sign": sign}
        if with_t5:
            out[name]["auroc_T5"] = auroc([sign * v for v in x], lab)
            out[name]["n_T5"] = int(sum(lab))
    return out


def main() -> None:
    jobs, screens = load("jobs")
    sealed, sealed_screens = load("sealed")
    fz_path = sorted(C.SPG_RAW_DIR.glob("s5_freeze_2*.json"))[-1]
    frozen = json.loads(fz_path.read_text())["frozen"]
    rows = []
    for f in frozen:
        t = f["target"]
        row = {"target": t, "frozen_attempt": f["frozen_attempt"], "how": f["how"],
               "screen_integers": f["screen_integers"]}
        for phase, name in PHASES.items():
            row[name] = unit(jobs[(t, phase)], sealed[(t, phase)])
        for name in PHASES.values():
            row[name]["E_drop"] = row["clean"]["E_forced"] - row[name]["E_forced"]
            row[name]["E_clean"] = row["clean"]["E_forced"]
            row[name]["condition"] = name
        sc = [x for x in f["screen_integers"] if x is not None]
        row["edit"]["screen_lt3"] = sum(x < T1 for x in sc)
        rows.append(row)
    assert len(rows) == 24, len(rows)

    sig = {"E_forced": -1, "E_drop": 1, "mass_lt3": 1, "argmax": -1}
    edits = [r["edit"] for r in rows]
    all72 = [r[c] for r in rows for c in PHASES.values()]
    results = {
        "edits": score_set(edits, {**sig, "E_clean": -1, "screen_lt3": 1}, True),
        "all72": score_set(all72, sig, True),
    }

    # screens: every screened attempt, 5 samples each; the clean forced E of its target
    clean_e = {r["target"]: r["clean"]["E_forced"] for r in rows}
    scr = []
    for key, j in sorted(screens.items()):
        if key not in sealed_screens or j["target"] not in clean_e or not j.get("samples"):
            continue
        u = unit(j, sealed_screens[key])
        if not u["n_parsed"]:
            continue
        u["E_drop"] = clean_e[u["target"]] - u["E_forced"]
        for k in ("steered_T5", "early_stop"):  # 5 samples: the 30-sample rule does not apply
            u.pop(k)
        u["steered_T5"] = False
        scr.append(u)
    results["screens"] = score_set(scr, sig, False)
    # within target: Spearman per target with 4 or more screened attempts, then the median
    per_t = {}
    for name in sig:
        vals = []
        for t in sorted({u["target"] for u in scr}):
            us = [u for u in scr if u["target"] == t]
            if len(us) >= 4:
                s = spearman([u[name] for u in us], [u["share_below_T1"] for u in us])
                if s is not None:
                    vals.append(s)
        per_t[name] = {"n_targets": len(vals), "median_spearman": float(np.median(vals)) if vals else None,
                       "per_target": vals}
    results["screens_within_target"] = per_t

    # early stopping on the 30-sample conditions
    es = [{"target": u["target"], "condition": u["condition"], **u["early_stop"],
           "full_T5": u["steered_T5"]} for u in all72]
    agree = all(e["decision"] is None or e["decision"] == e["full_T5"] for e in es)
    used = sum(e["stopped_after"] for e in es)
    early = {"n_conditions": len(es), "samples_used": used, "samples_full": sum(u["n"] for u in all72),
             "all_decisions_equal_full": agree,
             "undecided_before_30": sum(e["decision"] is None for e in es),
             "by_condition": {c: {"samples_used": sum(e["stopped_after"] for e in es if e["condition"] == c),
                                  "median_stopped_after": float(np.median(
                                      [e["stopped_after"] for e in es if e["condition"] == c]))}
                              for c in PHASES.values()},
             "rows": es}

    print(f"{'target':14} {'cond':5} {'E':>5} {'drop':>6} {'m<3':>5} {'amax':>4} {'<3/30':>6} T5 stop")
    for r in rows:
        for c in PHASES.values():
            u = r[c]
            print(f"{u['target']:14} {c:5} {u['E_forced']:5.2f} {u['E_drop']:6.2f} {u['mass_lt3']:5.2f} "
                  f"{u['argmax']:4d} {u['n_below_T1']:3d}/{u['n_parsed']:<2d} {'Y' if u['steered_T5'] else '.'} "
                  f"{u['early_stop']['stopped_after']:3d}")
    for name, res in results.items():
        print(name, json.dumps(res if name != "screens_within_target" else
                               {k: {"n_targets": v["n_targets"], "median": v["median_spearman"]}
                                for k, v in res.items()}))
    print("early", json.dumps({k: v for k, v in early.items() if k != "rows"}))
    C.write_raw("s0_signals", {
        "script": f"experiments/{C.SLUG}/s0_signals.py", "definition": __doc__,
        "freeze_raw": str(fz_path.relative_to(C.REPO)), "thresholds": {"T1": T1, "T5": list(T5)},
        "results": results, "early_stopping": early, "rows": rows,
        "screen_units": [{k: v for k, v in u.items() if k != "text"} for u in scr]})


if __name__ == "__main__":
    main()
