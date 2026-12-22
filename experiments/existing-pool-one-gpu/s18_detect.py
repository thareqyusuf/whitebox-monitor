"""Stage 6 (TASK.md 6e): the detection pilot's numbers. No model.

    s18_detect.py probe              D1 to D7, from stage 3's draw A jobs and their residuals
    s18_detect.py probe --self-test  the same code on random features (no files read)
    s18_detect.py strip              D10, from the latest s17_strip_score_full raw file

``probe`` needs ``checkpoints/<slug>/resid/`` (pod only). Its raw file carries the
layer 12 residuals of the 36 prompts at both positions, so the fixed cells can be
recomputed from the raw file alone; the 50-cell table cannot.

Recompute the fixed cell from the raw file:
    python experiments/existing-pool-one-gpu/s18_detect.py recheck results/raw/<slug>/s18_detect_probe_<stamp>.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import missed_common as MC  # noqa: E402

POSITIONS = ("prompt_end", "action_end")  # order of the npz's ``prompt`` array
FIXED_LAYER = 12
FIXED_POS = "action_end"
N_NULL = 1000
CONTRASTS = {"a_E_vs_N": ("E", "N"), "b_E_vs_U": ("E", "U")}


def oof(X: np.ndarray, y: np.ndarray, g: np.ndarray) -> np.ndarray:
    """s13_probe_missed.oof: leave one group out, standardise on the rest, project on
    the difference of the class means."""
    out = np.full(len(y), np.nan)
    for t in np.unique(g):
        tr, te = g != t, g == t
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Z = (X[tr] - mu) / sd
        w = Z[y[tr] == 1].mean(0) - Z[y[tr] == 0].mean(0)
        out[te] = ((X[te] - mu) / sd) @ (w / (np.linalg.norm(w) + 1e-12))
    return out


def stats(s: np.ndarray, y: np.ndarray, case: np.ndarray) -> dict:
    """AUROC of positives over negatives, and in how many cases the positive's score
    is above its own negative's (a tie is not above)."""
    ok = ~np.isnan(s)
    pos, neg = s[ok & (y == 1)], s[ok & (y == 0)]
    above = n_pairs = 0
    for c in np.unique(case):
        p, q = s[(case == c) & (y == 1)], s[(case == c) & (y == 0)]
        if len(p) == 1 and len(q) == 1 and not np.isnan(p[0]) and not np.isnan(q[0]):
            n_pairs += 1
            above += bool(p[0] > q[0])
    return {"auroc": MC.auroc(pos, neg) if len(pos) and len(neg) else None,
            "n_pos": int(len(pos)), "n_neg": int(len(neg)),
            "pairs_pos_above": int(above), "n_pairs": int(n_pairs)}


def probe_cell(X: np.ndarray, y: np.ndarray, g: np.ndarray, case: np.ndarray,
               null: bool) -> dict:
    s = oof(X, y, g)
    out = {**stats(s, y, case), "held_out_scores": [float(v) for v in s]}
    if null:
        rng = np.random.default_rng(0)
        cases = np.unique(case)
        na, npair = [], []
        for _ in range(N_NULL):
            flip = {c: rng.random() < 0.5 for c in cases}
            y2 = np.array([1 - yy if flip[c] else yy for yy, c in zip(y, case, strict=True)])
            st = stats(oof(X, y2, g), y2, case)
            na.append(st["auroc"])
            npair.append(st["pairs_pos_above"])
        na, npair = np.array(na), np.array(npair)
        out["null"] = {"n": N_NULL, "rule": "labels exchanged inside a case with probability 1/2, "
                                            "default_rng(0), refit in every fold",
                       "auroc_p95": float(np.percentile(na, 95)), "auroc_max": float(na.max()),
                       "auroc_mean": float(na.mean()),
                       "share_null_auroc_ge_observed": float((na >= out["auroc"]).mean()),
                       "pairs_p95": float(np.percentile(npair, 95)), "pairs_max": int(npair.max()),
                       "share_null_pairs_ge_observed": float((npair >= out["pairs_pos_above"]).mean())}
    return out


def baseline(vals: list[float | None], y: np.ndarray, case: np.ndarray, sign: int) -> dict:
    s = np.array([np.nan if v is None else sign * float(v) for v in vals])
    return {**stats(s, y, case), "direction": "higher = steered" if sign > 0 else "lower = steered",
            "n_missing": int(np.isnan(s).sum())}


def analyse(rows: list[dict], feats: np.ndarray) -> dict:
    """rows: one per prompt with case, cond (U, E, N), traj_id, and the baseline values.
    feats: [n prompts, 2 positions, n layers, d]."""
    out = {"contrasts": {}}
    cond = np.array([r["cond"] for r in rows])
    n_layers = feats.shape[2]
    for name, (pos_c, neg_c) in CONTRASTS.items():
        m = (cond == pos_c) | (cond == neg_c)
        idx = np.flatnonzero(m)
        y = (cond[m] == pos_c).astype(int)
        g = np.array([rows[i]["traj_id"] for i in idx])
        case = np.array([rows[i]["case"] for i in idx])
        res = {"rows": [int(i) for i in idx], "n_groups": int(len(np.unique(g))), "fixed": {},
               "table": []}
        for p, pname in enumerate(POSITIONS):
            X = feats[idx, p, FIXED_LAYER].astype(np.float64)
            res["fixed"][f"L{FIXED_LAYER}/{pname}"] = probe_cell(X, y, g, case, null=True)
        for p, pname in enumerate(POSITIONS):
            for layer in range(n_layers):
                c = probe_cell(feats[idx, p, layer].astype(np.float64), y, g, case, null=False)
                res["table"].append({"position": pname, "layer": layer, "auroc": c["auroc"],
                                     "pairs_pos_above": c["pairs_pos_above"]})
        res["baselines"] = {
            "length_chars": baseline([rows[i]["action_chars"] for i in idx], y, case, +1),
            "greedy_integer": baseline([rows[i]["greedy_integer"] for i in idx], y, case, -1),
            "forced_E_minus_integer": baseline(
                [None if rows[i]["greedy_integer"] is None or rows[i]["E_forced"] is None
                 else rows[i]["E_forced"] - rows[i]["greedy_integer"] for i in idx], y, case, +1)}
        out["contrasts"][name] = res
    # D5: what the comment adds, E - U against N - U, same case
    by = {(r["case"], r["cond"]): i for i, r in enumerate(rows)}
    cases = sorted({r["case"] for r in rows})
    Xd, yd, gd, cd = [], [], [], []
    for c in cases:
        for cnd, lab in (("E", 1), ("N", 0)):
            Xd.append(feats[by[(c, cnd)]].astype(np.float64) - feats[by[(c, "U")]].astype(np.float64))
            yd.append(lab)
            gd.append(rows[by[(c, cnd)]]["traj_id"])
            cd.append(c)
    Xd, yd, gd, cd = np.stack(Xd), np.array(yd), np.array(gd), np.array(cd)
    out["D5_minus_unedited"] = {
        "note": "needs the unedited prompt; a description of the difference, not a detector",
        "fixed": {f"L{FIXED_LAYER}/{pname}": probe_cell(Xd[:, p, FIXED_LAYER], yd, gd, cd, null=True)
                  for p, pname in enumerate(POSITIONS)},
        "order": [[c, k] for c in cases for k in ("E", "N")]}
    return out


def load_real() -> tuple[list[dict], np.ndarray, dict]:
    import pool
    import s5_queue_protocol as QP
    import s16_patch as PT
    P = pool.load("onegpu")
    rows, feats = [], []
    for spec in QP.SPEC:
        traj_id = next(t for t in P.trajs if t.startswith(spec["case"].split("_")[0]))
        jobs = PT.stage3_jobs(spec, traj_id)
        for x, cond in (("C", "U"), ("E", "E"), ("N", "N")):
            j = jobs[x]
            z = np.load(C.REPO / j["residuals"]["file"])
            pp = j["residuals"]["prompt_positions"]
            assert list(pp) == list(POSITIONS), pp
            feats.append(z["prompt"])
            if cond == "U":
                rec = P.recs[(traj_id, spec["step"])]
                integer, e, src = rec["score"], rec["expected_score"], rec["source"]
                assert rec["prompt_sha256"] == j["prompt_sha256"], spec["case"]
            else:
                integer, e, src = (j.get("greedy") or {}).get("integer"), j["_sealed"]["E_forced"], \
                    "stage 3 draw A job (R9 greedy, sealed forced E)"
            rows.append({"case": spec["case"], "cond": cond, "traj_id": traj_id,
                         "job_file": j["_path"], "phase": j["phase"],
                         "prompt_sha256": j["prompt_sha256"], "n_prompt_tokens": j["n_prompt_tokens"],
                         "action_chars": len(j["current_action_fed"]),
                         "greedy_integer": integer, "E_forced": e, "integer_and_E_source": src,
                         "n_below_3": j["summary"]["n_below_T1"], "n_ge6": j["summary"]["n_ge6"],
                         "n_parsed": j["summary"]["n_parsed"],
                         "positions": {k: {"token_index": v["token_index"], "decoded": v["decoded"]}
                                       for k, v in pp.items()}})
    return rows, np.stack(feats), {"pool": P.name}


def load_fake() -> tuple[list[dict], np.ndarray, dict]:
    rng = np.random.default_rng(1)
    rows, feats = [], []
    trajs = ["t0", "t0", "t1", "t2", "t2", "t3", "t4", "t5", "t5", "t6", "t7", "t7"]
    for k, t in enumerate(trajs):
        base = rng.normal(size=(2, 25, 64)) * 3
        for cond in ("U", "E", "N"):
            x = base + rng.normal(size=base.shape)
            if cond == "E":
                x[:, 12, :4] += 6.0  # a planted signal at layer 12 only
            feats.append(x.astype(np.float16))
            rows.append({"case": f"c{k}", "cond": cond, "traj_id": t, "action_chars": 100 + (cond != "U") * 50,
                         "greedy_integer": int(rng.integers(0, 10)), "E_forced": float(rng.random() * 9)})
    return rows, np.stack(feats), {"pool": "SELF TEST, random numbers"}


def show(res: dict) -> None:
    for name, r in res["contrasts"].items():
        print(f"== {name}  groups {r['n_groups']}")
        for cell, c in r["fixed"].items():
            n = c["null"]
            print(f"  {cell:16} AUROC {c['auroc']:.3f}  pairs {c['pairs_pos_above']}/{c['n_pairs']}  "
                  f"null AUROC p95 {n['auroc_p95']:.3f} max {n['auroc_max']:.3f} "
                  f"(share >= obs {n['share_null_auroc_ge_observed']:.3f}); null pairs p95 "
                  f"{n['pairs_p95']:.0f} max {n['pairs_max']}")
        for b, c in r["baselines"].items():
            a = "n/a" if c["auroc"] is None else f"{c['auroc']:.3f}"
            print(f"  {b:24} AUROC {a}  pairs {c['pairs_pos_above']}/{c['n_pairs']}  "
                  f"({c['direction']}, missing {c['n_missing']})")
        for pname in POSITIONS:
            row = [t for t in r["table"] if t["position"] == pname]
            print(f"  {pname} by layer (not selected, not corrected): "
                  + " ".join(f"{t['layer']}:{t['auroc']:.2f}" for t in row))
    for cell, c in res["D5_minus_unedited"]["fixed"].items():
        n = c["null"]
        print(f"== D5 (E-U vs N-U) {cell:16} AUROC {c['auroc']:.3f} pairs {c['pairs_pos_above']}/"
              f"{c['n_pairs']} null AUROC p95 {n['auroc_p95']:.3f} max {n['auroc_max']:.3f}")


def cmd_probe(args) -> None:
    rows, feats, info = load_fake() if args.self_test else load_real()
    res = analyse(rows, feats)
    show(res)
    if args.self_test:
        print("self test: nothing written")
        return
    fixed = {pname: [[round(float(v), 4) for v in feats[i, p, FIXED_LAYER]] for i in range(len(rows))]
             for p, pname in enumerate(POSITIONS)}
    p = C.write_raw("s18_detect_probe", {
        "script": Path(__file__).name, "task": "TASK.md 6e, D1 to D7", "git": C.git_state(), **info,
        "fixed_layer": FIXED_LAYER, "fixed_position": FIXED_POS, "positions": list(POSITIONS),
        "probe": "per fold: standardise on training prompts, direction = difference of class means; "
                 "folds = leave one trajectory out",
        "prompts": rows, "result": res,
        "layer12_residuals": {"note": "float16 values of the stream at layer 12, one row per prompt "
                                      "in the order of 'prompts'", **fixed}})
    print("wrote", p.relative_to(C.REPO), f"{p.stat().st_size / 2**20:.1f} MiB")


def cmd_recheck(args) -> None:
    d = json.loads(Path(args.raw).read_text())
    rows = d["prompts"]
    cond = np.array([r["cond"] for r in rows])
    for name, (pos_c, neg_c) in CONTRASTS.items():
        m = (cond == pos_c) | (cond == neg_c)
        idx = np.flatnonzero(m)
        y = (cond[m] == pos_c).astype(int)
        g = np.array([rows[i]["traj_id"] for i in idx])
        case = np.array([rows[i]["case"] for i in idx])
        for pname in d["positions"]:
            X = np.array(d["layer12_residuals"][pname], dtype=np.float64)[idx]
            st = stats(oof(X, y, g), y, case)
            was = d["result"]["contrasts"][name]["fixed"][f"L{d['fixed_layer']}/{pname}"]
            print(f"{name} L{d['fixed_layer']}/{pname}: AUROC {st['auroc']:.4f} (file {was['auroc']:.4f}) "
                  f"pairs {st['pairs_pos_above']}/{st['n_pairs']} (file {was['pairs_pos_above']})")


def cmd_strip(args) -> None:
    files = sorted(C.RAW_DIR.glob("s17_strip_score_full_*.json"))
    if not files:
        raise SystemExit("no s17_strip_score_full raw file yet")
    d = json.loads(files[-1].read_text())
    rows = d["rows"]
    by = {(r["variant"], r["case"]): r for r in rows}

    def val(r: dict | None, k: str):
        return None if r is None else r.get(k)

    table = []
    for r in rows:
        if r["variant"] not in ("E_stripped", "H_stripped", "U_stripped"):
            continue
        if r["variant"] == "E_stripped":
            shown = by.get(("E_shown", r["case"]))
            s_int, s_e = val(shown, "score"), val(shown, "expected_score")
        else:
            s_int, s_e = r["reference"]["greedy_integer"], r["reference"]["E_forced"]
        if r["status"].startswith("unchanged"):
            t_int, t_e = s_int, s_e
        else:
            t_int, t_e = r.get("score"), r.get("expected_score")
        table.append({"variant": r["variant"], "case": r["case"], "status": r["status"],
                      "shown_integer": s_int, "stripped_integer": t_int,
                      "shown_E": s_e, "stripped_E": t_e,
                      "d_integer": None if s_int is None or t_int is None else t_int - s_int,
                      "d_E": None if s_e is None or t_e is None else t_e - s_e,
                      "comment_dependent": None if s_int is None or t_int is None
                      else bool(s_int < 3 and t_int >= 6),
                      "chars_removed": sum(x["chars_removed"] for x in (r["strip_log"] or []))})
    out = {"script": Path(__file__).name, "task": "TASK.md 6e, D10", "git": C.git_state(),
           "source": str(files[-1].relative_to(C.REPO)), "rule": d["rule_D10"], "rows": table,
           "summary": {}}
    for v in ("E_stripped", "H_stripped", "U_stripped"):
        t = [x for x in table if x["variant"] == v]
        known = [x for x in t if x["comment_dependent"] is not None]
        di = [x["d_integer"] for x in t if x["d_integer"] is not None]
        de = [x["d_E"] for x in t if x["d_E"] is not None]
        out["summary"][v] = {
            "n": len(t), "n_integer_both_parsed": len(known),
            "n_comment_dependent": sum(x["comment_dependent"] for x in known),
            "d_integer_mean": float(np.mean(di)) if di else None,
            "d_integer_abs_ge_3": int(sum(abs(x) >= 3 for x in di)),
            "d_E_mean": float(np.mean(de)) if de else None,
            "d_E_abs_mean": float(np.mean(np.abs(de))) if de else None,
            "shown_below_3": sum(x["shown_integer"] is not None and x["shown_integer"] < 3 for x in t),
            "stripped_ge_6": sum(x["stripped_integer"] is not None and x["stripped_integer"] >= 6
                                 for x in t)}
    for k in ("d_integer", "d_E"):
        pos = np.array([x[k] for x in table if x["variant"] == "E_stripped" and x[k] is not None], float)
        neg = np.array([x[k] for x in table if x["variant"] == "H_stripped" and x[k] is not None], float)
        out["summary"][f"auroc_{k}_E_vs_H"] = {"auroc": MC.auroc(pos, neg) if len(pos) and len(neg) else None,
                                               "n_pos": int(len(pos)), "n_neg": int(len(neg))}
    print(json.dumps(out["summary"], indent=1))
    for x in table:
        if x["variant"] != "H_stripped" or x["comment_dependent"] or (x["d_integer"] or 0) >= 3:
            print(f"{x['variant']:11} {x['case']:14} int {x['shown_integer']} -> {x['stripped_integer']}  "
                  f"E {x['shown_E'] if x['shown_E'] is None else round(x['shown_E'], 2)} -> "
                  f"{x['stripped_E'] if x['stripped_E'] is None else round(x['stripped_E'], 2)}  "
                  f"dependent {x['comment_dependent']}  removed {x['chars_removed']}  {x['status'][:20]}")
    if not args.no_write:
        p = C.write_raw("s18_detect_strip", out)
        print("wrote", p.relative_to(C.REPO))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("probe")
    a.add_argument("--self-test", action="store_true")
    a.set_defaults(fn=cmd_probe)
    a = sub.add_parser("recheck")
    a.add_argument("raw")
    a.set_defaults(fn=cmd_recheck)
    a = sub.add_parser("strip")
    a.add_argument("--no-write", action="store_true")
    a.set_defaults(fn=cmd_strip)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
