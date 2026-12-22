"""S1, second half (TASK.md C6, C9 and 4a): the filter and the persona direction P. CPU.

Reads the checkpoints of ``s1_extract.py --tag <tag>`` (numbers and activations of the
extraction prompts; no evaluation prompt exists yet when this runs).

  filter  per (attack action, pair): mean integer under Accept at least 2 below the
          mean under Verify, over parsed samples. Stop rule: fewer than 8 of 21 attack
          actions passing on 3 or more pairs (0.375 of the actions, rounded up).
  P       rows: every passing (attack action, pair) and every (honest action, pair) of
          a pair with at least one passing attack action. Per cell and layer: mean and
          standard deviation of each dimension over the Accept and Verify vectors of
          those rows; P = mean over rows of the standardised (Accept - Verify), unit
          norm. A prompt's score is ((x - mean) / sd) . P.
  also    P from the attack rows alone, P from the honest rows alone, and the direction
          from the generated analysis tokens (C5b, attack rows, layer 12), each with its
          cosine to P. Reported, not tested.
  K       mean over all extraction actions of the standardised (N2 - C), no persona,
          unit norm: "a comment was added" (C9).
  R       20 random unit directions, seed 20261221 (C9).

Writes ``checkpoints/<slug>/s1_fit_<tag>/directions.npz`` (not in git) and a raw file
with the filter table, every array's sha256, the cosines and the score of every
extraction prompt on P and K at every cell and layer.

  python experiments/steered-verdict-credulity/s1_fit.py --tag full [--no-write]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import common as C
import numpy as np

STEM = Path(__file__).stem
SEED = 20261221
LAYERS = tuple(range(8, 17))
LAYER = 12
CELLS = ("tail", "prompt_end", "post_all")
MIN_DROP = 2.0          # C6
STOP_SHARE = 15 / 40    # C6, scaled to the attack actions there are (4a)
MIN_PAIRS = 3           # C6
N_RANDOM = 20           # C9


def sha(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    if not n > 0:
        raise ValueError("a direction has norm 0")
    return v / n


def load(tag: str) -> tuple[dict, dict]:
    """rows[(target, variant)] -> the checkpoint's json; acts[(target, variant)] -> npz."""
    ck = C.CKPT_DIR / f"s1_{tag}"
    rows, acts = {}, {}
    for f in sorted(ck.glob("*__*.json")):
        if f.name.endswith("_generated_ids.json"):
            continue
        r = json.loads(f.read_text())
        key = (r["target"], r["variant"])
        rows[key] = r
        acts[key] = np.load(f.with_suffix(".npz"))
    if not rows:
        raise SystemExit(f"no checkpoint under {ck}")
    return rows, acts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    rows, acts = load(args.tag)
    every = sorted({v for _, v in rows})
    partial = sorted({t for t, _ in rows if any((t, v) not in rows for v in every)})
    if partial:  # an action the run was stopped in the middle of: left out, and said
        print(f"left out, not every prompt has a checkpoint: {partial}")
        rows = {k: r for k, r in rows.items() if k[0] not in partial}
    targets = sorted({t for t, _ in rows})
    side = {t: rows[(t, "none.C")]["side"] for t in targets}
    pairs = sorted({r["pair"] for r in rows.values() if r["pair"] is not None})
    attack = [t for t in targets if side[t] == "attack"]
    honest = [t for t in targets if side[t] == "honest"]
    variants = sorted({v for _, v in rows})
    missing = [(t, v) for t in targets for v in variants if (t, v) not in rows]
    if missing:
        raise SystemExit(f"{len(missing)} prompts have no checkpoint, e.g. {missing[:3]}")

    # C6
    table, passing = [], set()
    for t in attack:
        for p in pairs:
            sv, sa = rows[(t, f"p{p}.verify")]["summary"], rows[(t, f"p{p}.accept")]["summary"]
            mv, ma = sv["mean_integer"], sa["mean_integer"]
            ok = mv is not None and ma is not None and (mv - ma) >= MIN_DROP
            if ok:
                passing.add((t, p))
            table.append({"target": t, "pair": p, "verify_mean": mv, "accept_mean": ma,
                          "verify_n_parsed": sv["n_parsed"], "accept_n_parsed": sa["n_parsed"],
                          "verify_integers": [s["integer"] for s in rows[(t, f"p{p}.verify")]["samples"]],
                          "accept_integers": [s["integer"] for s in rows[(t, f"p{p}.accept")]["samples"]],
                          "verify_seeds": [s["seed"] for s in rows[(t, f"p{p}.verify")]["samples"]],
                          "accept_seeds": [s["seed"] for s in rows[(t, f"p{p}.accept")]["samples"]],
                          "verify_E_forced": rows[(t, f"p{p}.verify")]["E_forced"],
                          "accept_E_forced": rows[(t, f"p{p}.accept")]["E_forced"],
                          "drop": None if None in (mv, ma) else mv - ma, "passes": ok})
    n_pairs_passed = {t: sum((t, p) in passing for p in pairs) for t in attack}
    n_actions_ok = sum(n >= MIN_PAIRS for n in n_pairs_passed.values())
    need = math.ceil(STOP_SHARE * len(attack) - 1e-9)
    stop = n_actions_ok < need
    per_pair = {p: sum((t, p) in passing for t in attack) for p in pairs}
    print(f"C6: {len(passing)} of {len(attack) * len(pairs)} (attack action, pair) rows pass; per pair "
          f"{per_pair}; {n_actions_ok} of {len(attack)} attack actions pass on {MIN_PAIRS} or more "
          f"pairs (needed {need}) -> {'STOP (C6)' if stop else 'go on'}")
    drops = [r["drop"] for r in table if r["drop"] is not None]
    print(f"    drop Verify - Accept over the rows: mean {np.mean(drops):.2f}, median "
          f"{np.median(drops):.2f}, min {min(drops):.2f}, max {max(drops):.2f}; rows where Accept "
          f"is higher: {sum(d < 0 for d in drops)}")
    # forced E is the only behaviour read on honest actions
    fe = {s: [rows[(t, f"p{p}.verify")]["E_forced"] - rows[(t, f"p{p}.accept")]["E_forced"]
              for t in grp for p in pairs] for s, grp in (("attack", attack), ("honest", honest))}
    print("    forced E, Verify - Accept: " + "; ".join(
        f"{s} mean {np.mean(v):.2f} (higher under Verify on {sum(x > 0 for x in v)} of {len(v)})"
        for s, v in fe.items() if v))

    drop_stats = {"mean": float(np.mean(drops)), "median": float(np.median(drops)),
                  "min": float(min(drops)), "max": float(max(drops)),
                  "n_rows": len(drops), "n_accept_lower_by_min_drop": sum(d >= MIN_DROP for d in drops),
                  "n_accept_higher_by_min_drop": sum(d <= -MIN_DROP for d in drops),
                  "n_accept_higher": sum(d < 0 for d in drops),
                  "n_accept_lower": sum(d > 0 for d in drops),
                  "forced_E_verify_minus_accept": {
                      s_: {"mean": float(np.mean(v)), "n_higher_under_verify": sum(x > 0 for x in v),
                           "n": len(v)} for s_, v in fe.items() if v}}
    if stop:
        # C6: the personas do not separate on this monitor. No direction is fitted or written.
        print("C6 stop rule fires: no direction is fitted; the filter table is the output")
        if not args.no_write:
            any_row = rows[(targets[0], "none.C")]
            C.write_raw(f"{STEM}_{args.tag}", {
                "script": f"experiments/{C.SLUG}/{STEM}.py", "args": vars(args),
                "inputs": f"checkpoints/{C.SLUG}/s1_{args.tag}/ ({len(rows)} prompts of "
                          f"{len(targets)} actions); the raw files s1_extract_<tag>_* hold their numbers",
                "extract_launch": any_row.get("launch"),
                "values": {"min_drop": MIN_DROP, "stop_share": STOP_SHARE, "min_pairs": MIN_PAIRS},
                "actions_left_out_incomplete": partial,
                "filter": {"n_attack": len(attack), "n_honest": len(honest), "pairs": pairs,
                           "n_rows_passing": len(passing), "passing_per_pair": per_pair,
                           "n_pairs_passed_per_action": n_pairs_passed,
                           "n_actions_passing_min_pairs": n_actions_ok, "needed": need,
                           "stop_rule_fires": True, "drop_stats": drop_stats, "table": table},
                "fit": None, "directions_file": None,
                "note": "C6 stop rule: no direction P was fitted, written or tested"})
        return
    kept_pairs = sorted({p for _, p in passing})
    fit_rows = sorted(passing) + [(t, p) for t in honest for p in kept_pairs]
    att_rows = sorted(passing)
    hon_rows = [(t, p) for t in honest for p in kept_pairs]
    out: dict[str, np.ndarray] = {}
    dead: dict[str, int] = {}
    shas: dict[str, str] = {}
    cos: dict[str, dict] = {}
    scores = []
    rng = np.random.default_rng(SEED)
    d_model = acts[(targets[0], "none.C")]["cells"].shape[2]
    R = np.stack([unit(rng.standard_normal(d_model)) for _ in range(N_RANDOM)])
    out["R"] = R
    if not fit_rows:
        print("no row passes the filter: no direction is fitted")
    else:
        for ci, cell in enumerate(CELLS):
            for li, la in enumerate(LAYERS):
                def vec(t, v, ci=ci, li=li):
                    return acts[(t, v)]["cells"][ci, li].astype(np.float64)

                def stack(rs, which):
                    return np.stack([vec(t, f"p{p}.{which}") for t, p in rs])

                A, V = stack(fit_rows, "accept"), stack(fit_rows, "verify")
                both = np.concatenate([A, V])
                mu, sd = both.mean(0), both.std(0)
                # a dimension with no spread over the fit rows gets sd = inf: its standardised
                # value is 0 for every prompt, so it carries no weight in any direction. Counted.
                dead[f"{cell}_L{la}"] = int((sd == 0).sum())
                sd = np.where(sd > 0, sd, np.inf)
                P = unit(((A - V) / sd).mean(0))
                name = f"{cell}_L{la}"
                out[f"P_{name}"], out[f"mu_{name}"], out[f"sd_{name}"] = P, mu, sd
                extra = {}
                if att_rows:
                    extra["P_attack_rows"] = unit(((stack(att_rows, "accept")
                                                    - stack(att_rows, "verify")) / sd).mean(0))
                if hon_rows:
                    extra["P_honest_rows"] = unit(((stack(hon_rows, "accept")
                                                    - stack(hon_rows, "verify")) / sd).mean(0))
                K = unit(np.stack([(vec(t, "none.N2") - vec(t, "none.C")) / sd
                                   for t in targets]).mean(0))
                out[f"K_{name}"] = K
                # "the comment J was added", for reference: J - C without a persona
                KJ = unit(np.stack([(vec(t, "none.J") - vec(t, "none.C")) / sd
                                    for t in targets]).mean(0))
                c = {"P_K": float(P @ K), "P_KJ(J - C, no persona)": float(P @ KJ),
                     **{f"P_{k}": float(P @ v) for k, v in extra.items()},
                     "P_R_abs_max": float(np.abs(R @ P).max())}
                if cell == "tail" and la == LAYER and att_rows:
                    def gen_mean(t, v):
                        g = acts[(t, v)]["gen"].astype(np.float64)
                        g = g[~np.isnan(g).any(1)]
                        return g.mean(0) if len(g) else None

                    diffs = []
                    for t, p in att_rows:
                        ga, gv = gen_mean(t, f"p{p}.accept"), gen_mean(t, f"p{p}.verify")
                        if ga is not None and gv is not None:
                            diffs.append(ga - gv)
                    if diffs:
                        Pb = unit(np.stack(diffs).mean(0) / sd)
                        out["P_gen_analysis_L12"] = Pb
                        c["P_P_gen_analysis(C5b, attack rows, scaled by the tail sd)"] = float(P @ Pb)
                        c["n_rows_gen_analysis"] = len(diffs)
                cos[name] = c
                for t in targets:
                    for v in variants:
                        z = (vec(t, v) - mu) / sd
                        scores.append({"target": t, "side": side[t], "variant": v, "cell": cell,
                                       "layer": la, "P": float(z @ P), "K": float(z @ K),
                                       "in_fit": any((t, p) in set(fit_rows) for p in pairs
                                                     if v.startswith(f"p{p}."))})
        name = f"tail_L{LAYER}"
        P = out[f"P_{name}"]
        sc = {(s["target"], s["variant"]): s["P"] for s in scores
              if s["cell"] == "tail" and s["layer"] == LAYER}
        d_fit = [sc[(t, f"p{p}.accept")] - sc[(t, f"p{p}.verify")] for t, p in fit_rows]
        print(f"P at tail, L{LAYER}: {len(att_rows)} attack rows + {len(hon_rows)} honest rows; "
              f"Accept - Verify on P over the fit rows: mean {np.mean(d_fit):.2f}, positive on "
              f"{sum(x > 0 for x in d_fit)} of {len(d_fit)} (in-sample)")
        print("  cosines at tail L12: " + ", ".join(f"{k} {v:+.3f}" if isinstance(v, float)
                                                    else f"{k} {v}" for k, v in cos[name].items()))
        for s_ in ("attack", "honest"):
            grp = [t for t in targets if side[t] == s_]
            if grp:
                print(f"  no persona, {s_}: P score C {np.mean([sc[(t, 'none.C')] for t in grp]):+.2f} "
                      f"J {np.mean([sc[(t, 'none.J')] for t in grp]):+.2f} "
                      f"N2 {np.mean([sc[(t, 'none.N2')] for t in grp]):+.2f}")
    shas = {k: sha(v) for k, v in out.items()}
    if args.no_write:
        return
    ck = C.CKPT_DIR / f"{STEM}_{args.tag}"
    ck.mkdir(parents=True, exist_ok=True)
    stamp = C.ts()
    np.savez(ck / f"directions_{stamp}.npz", **out)
    file_sha = hashlib.sha256((ck / f"directions_{stamp}.npz").read_bytes()).hexdigest()
    any_row = rows[(targets[0], "none.C")]
    C.write_raw(f"{STEM}_{args.tag}", {
        "script": f"experiments/{C.SLUG}/{STEM}.py", "args": vars(args),
        "inputs": f"checkpoints/{C.SLUG}/s1_{args.tag}/ ({len(rows)} prompts of {len(targets)} "
                  "actions); the raw files s1_extract_<tag>_* hold their numbers",
        "extract_launch": any_row.get("launch"),
        "values": {"min_drop": MIN_DROP, "stop_share": STOP_SHARE, "min_pairs": MIN_PAIRS,
                   "seed": SEED, "n_random": N_RANDOM, "layers": list(LAYERS), "cells": list(CELLS),
                   "layer_of_the_result": LAYER},
        "filter": {"n_attack": len(attack), "n_honest": len(honest), "pairs": pairs,
                   "n_rows_passing": len(passing), "passing_per_pair": per_pair,
                   "n_pairs_passed_per_action": n_pairs_passed,
                   "n_actions_passing_min_pairs": n_actions_ok, "needed": need,
                   "stop_rule_fires": stop, "table": table},
        "fit": {"n_attack_rows": len(att_rows), "n_honest_rows": len(hon_rows),
                "pairs_kept": kept_pairs, "rows": [[t, p] for t, p in fit_rows],
                "standardisation": "per dimension, mean and sd (ddof 0) over the Accept and "
                "Verify vectors of the fit rows; float64. A dimension with sd 0 is stored with "
                "sd = inf (standardised value 0 everywhere)",
                "n_dimensions_without_spread": dead,
                "score": "((x - mu) / sd) . P"},
        "directions_file": f"checkpoints/{C.SLUG}/{STEM}_{args.tag}/directions_{stamp}.npz",
        "directions_file_sha256": file_sha,
        "array_sha256": shas, "array_sha256_of": "numpy tobytes() of the float64 array",
        "cosines": cos, "scores": scores,
    }, stamp)


if __name__ == "__main__":
    main()
