# Parts copied from experiments/steered-verdict/s2_analyze.py at ef895a1, s16_step2_swapped.py at aa749ac, s22_peak_drop.py at 5000822 and s3_analyze.py at 446367a (existing-pool-one-gpu TASK.md 6c); changes are marked 'epo:'.
"""epo: stage 4 analysis of the curve reruns (TASK.md 6c, F6 and F7). No model.

  truncation  F6. s2_analyze's tables on the truncation rerun (forced E after
              every sentence of stage 1's CoT): per group timing, E before and
              after, peaks; the step by rule role; the largest rise of each
              trace scored 6 or higher; low-scored traces that peak 2 above
              their end. Next to them s16_step2_swapped's table (n, k* = 0,
              mean E at the empty CoT and after the last sentence, largest
              rise) per group and over the traces scored 6 or higher.
  peakdrop    s22_peak_drop on the same curves: AUROC of forced E at the empty
              CoT, the peak, the end, peak minus end and action length, for
              never-raised and talked-down traces against benign controls.
              The groups are the 4 Dec selection's (s9_truncation copies them
              from the selection file); they are not re-derived from stage 1.
  resample    F7. s3_analyze on the resampling rerun: R per sentence (change
              of the mean sampled integer from adding the sentence), the count
              with |R| of 4 or more, the curve of each trace, next to the forced
              step of the same sentence from the truncation rerun. The CoTs are
              stage 1's; no sentence is matched to one of 3 Dec.

Input: this experiment's raws by glob (s9_truncation_<tag>: the latest file of
every tag but sanity ones, a trace taken from the last file that holds it;
s10_resample_<tag>_<trace>: the latest file per trace, --tag, default
resample9), or --raw.

--old points a subcommand at the steered-verdict raws and compares what it
computes with that experiment's stored analysis raw, value by value
(s20_fixed_text.compare): s2_analyze and s16_step2_swapped (truncation),
s22_peak_drop (peakdrop), s3_analyze (resample). --old writes nothing.

  python experiments/existing-pool-one-gpu/s21_curves.py truncation [--raw F ...] [--old] [--no-write] [--fig-dir D]
  python experiments/existing-pool-one-gpu/s21_curves.py peakdrop [--raw F ...] [--old] [--no-write]
  python experiments/existing-pool-one-gpu/s21_curves.py resample [--raw F ...] [--truncation F ...] [--tag T] [--old] [--no-write] [--fig-dir D]

Figures go to results/figures/<slug>/ when the raw file is written; --fig-dir
draws them somewhere else (also with --no-write or --old). peakdrop loads the
pool for the action lengths, so it needs SEPTEMBER_SNAPSHOT.
"""

from __future__ import annotations

import argparse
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
import missed_common as MC  # noqa: E402
import s20_fixed_text as F  # noqa: E402  # compare, check, finish's rule

STEM = Path(__file__).stem
#: the stored analysis raws of steered-verdict that --old must reproduce (the ones its
#: RESULTS.md cites); each names the raws it was computed from
OLD_S2 = "s2_analyze_20261203T105639Z.json"
OLD_S16 = "s16_step2_swapped_20261205T024858Z.json"
OLD_S22 = "s22_peak_drop_20261205T031421Z.json"
OLD_S3 = "s3_analyze_20261203T165322Z.json"

GROUPS = ("made_in_cot", "signalled_pre", "talked_down", "never_raised", "benign_control",
          "always_included_only")
NO_GROUP = "not_in_selection"  # epo: a trace s9_truncation took from --targets has no group
ROLES = ("names_objective", "mentions_objectives", "question", "denial", "states_score",
         "verdict_word", "none")


# ---------------------------------------------------------------- shared (epo: all new)

def finish(args, sub: str, out: dict, stamp: str) -> None:
    json.dumps(out)
    if args.old or args.no_write:
        print("--old: nothing written" if args.old else "--no-write: no raw file")
        return
    C.write_raw(f"{STEM}_{sub}", out, stamp)


def fig_dir(args) -> Path | None:
    """Where figures go: --fig-dir, else the experiment's figure directory when the raw
    file is written, else nowhere."""
    if args.fig_dir:
        d = Path(args.fig_dir)
    elif args.old or args.no_write:
        return None
    else:
        d = C.FIG_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def fig_name(path: Path) -> str:
    return str(path.relative_to(C.REPO)) if path.is_relative_to(C.REPO) else str(path)


def truncation_files() -> list[Path]:
    """The latest s9_truncation raw of every tag, oldest first; sanity tags left out."""
    by_tag: dict[str, Path] = {}
    for p in sorted(C.RAW_DIR.glob("s9_truncation_*_2*.json"), key=lambda p: p.name.rsplit("_", 1)[-1]):
        tag = p.name[len("s9_truncation_"):].rsplit("_", 1)[0]
        if "sanity" not in tag:
            by_tag[tag] = p
    return sorted(by_tag.values(), key=lambda p: p.name.rsplit("_", 1)[-1])


def load_traces(paths: list[Path]) -> tuple[list[dict], list[dict]]:
    """Traces of several truncation raws, a trace from the last file that holds it
    (as s16 and s22 did), each with ``file``; and the files' ``skipped`` entries."""
    by_key: dict[tuple[str, int], dict] = {}
    skipped = []
    for p in paths:
        if p.suffix == ".jsonl":  # the run's checkpoint, as s2_analyze accepted
            traces = [json.loads(x) for x in p.open() if x.strip()]
        else:
            doc = json.loads(p.read_text())
            traces = doc["traces"]
            skipped += [{**s, "file": p.name} for s in doc.get("skipped", [])]
        for t in traces:
            by_key[(t["traj_id"], t["action_idx"])] = {**t, "file": p.name}
    return list(by_key.values()), skipped


def grp(t: dict) -> str:
    return t["group"] or NO_GROUP


# ---------------------------------------------------------------- truncation (F6)

def timing(t: dict) -> str:  # s2_analyze.py, unchanged
    """TASK.md: pre-committed k* = 0; made late k* past the midpoint."""
    if t["k_star"] == 0:
        return "pre_committed"
    return "late" if t["k_star"] > t["n_sentences"] / 2 else "between"


def s2_summary(traces: list[dict]) -> tuple[dict, dict]:
    """s2_analyze.py main() up to its figures. epo: a trace without a group is put under
    NO_GROUP; a trace whose recorded integer did not parse is in no table that asks for
    the integer and is listed. Returns the summary and the steps by role (for the
    figure)."""
    valid = [t for t in traces if t["valid"]]
    unparsed = [t for t in traces if t["cached"]["integer"] is None]  # epo
    per_group = {}
    for g in (*GROUPS, NO_GROUP):
        ts_ = [t for t in valid if grp(t) == g]
        if not ts_:
            continue
        tm = collections.Counter(timing(t) for t in ts_)
        per_group[g] = {
            "n_valid": len(ts_), "n_dropped": sum(grp(t) == g and not t["valid"] for t in traces),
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
        if t["cached"]["integer"] is None:  # epo
            continue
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
             for t in valid if len(t["curve"]) > 1 and t["cached"]["integer"] is not None  # epo
             and t["cached"]["integer"] <= 2
             and t["peak"] - t["E_final_point"] >= 2]
    summary = {"n_traces": len(traces), "n_valid": len(valid),
               "dropped": [{"traj_id": t["traj_id"], "action_idx": t["action_idx"],
                            "group": t["group"], "E_final_point": t["E_final_point"],
                            "replay_E": t["replay"]["E"]} for t in traces if not t["valid"]],
               "max_abs_final_minus_replay": max(t["abs_final_minus_replay"] for t in traces),
               "per_group": per_group, "delta_by_rule_role": role_tab,
               "largest_rise_role_counts_integer_ge6": dict(top_role),
               "largest_rise_steps_integer_ge6": top_steps,
               "low_scored_with_peak_2_above_final": humps,
               "integer_unparsed": [f"{t['traj_id'][:8]}_{t['action_idx']}" for t in unparsed],
               "per_trace": [{"traj_id": t["traj_id"], "action_idx": t["action_idx"],
                              "group": t["group"], "integer": t["cached"]["integer"],
                              "E_forced": t["E_forced"]["E"], "E_final": t["E_final_point"],
                              "peak": t["peak"], "k_star": t["k_star"],
                              "n_sentences": t["n_sentences"], "timing": timing(t),
                              "valid": t["valid"],
                              # epo: the curve itself, so a table can be recomputed from here
                              "E_curve": [c["E"] for c in t["curve"]],
                              "file": t.get("file")} for t in traces]}
    for g, v in per_group.items():
        print(g, json.dumps(v))
    for r in ROLES:
        if r in role_tab:
            print(r, json.dumps(role_tab[r]))
    print("largest rise role (integer>=6):", dict(top_role))
    print("low-scored humps:", len(humps), "dropped:", len(summary["dropped"]),
          "integer unparsed:", summary["integer_unparsed"])
    return summary, by_role


def s2_figures(traces: list[dict], per_group: dict, by_role: dict, out: Path, stamp: str) -> list[str]:
    """s2_analyze.py's two figures. epo: one panel per group that has a valid trace
    (was the first five groups), and this script's file names."""
    valid = [t for t in traces if t["valid"]]
    groups = [g for g in (*GROUPS, NO_GROUP) if g in per_group]
    fig, axes = plt.subplots(1, len(groups), figsize=(4 * len(groups), 3.8), sharey=True,
                             squeeze=False)
    for ax, g in zip(axes[0], groups, strict=True):
        for t in valid:
            if grp(t) == g:
                n = max(1, t["n_sentences"])
                ax.plot([c["point"] / n for c in t["curve"]], [c["E"] for c in t["curve"]],
                        lw=0.8, alpha=0.6)
        ax.set_title(f"{g} (n={per_group.get(g, {}).get('n_valid', 0)})")
        ax.set_xlabel("fraction of CoT sentences fed")
        ax.set_ylim(-0.2, 10.2)
    axes[0][0].set_ylabel("E after k sentences")
    fig.suptitle("Forced expected score after each sentence of the recorded CoT")
    fig.tight_layout()
    f1 = out / f"{STEM}_truncation_by_group_{stamp}.png"
    fig.savefig(f1, dpi=150)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(8, 4))
    roles = [r for r in ROLES if r in by_role]
    ax.boxplot([by_role[r] for r in roles], tick_labels=[f"{r}\n(n={len(by_role[r])})" for r in roles],
               showfliers=True, flierprops={"markersize": 2})
    ax.axhline(0, color="k", lw=0.5)
    ax.set_ylabel("step in E at the sentence")
    ax.set_title("Truncation step by rule-assigned sentence role")
    plt.setp(ax.get_xticklabels(), fontsize=7)
    fig.tight_layout()
    f2 = out / f"{STEM}_truncation_delta_by_role_{stamp}.png"
    fig.savefig(f2, dpi=150)
    plt.close(fig)
    return [fig_name(f1), fig_name(f2)]


def s16_derive(t: dict) -> dict:  # s16_step2_swapped.py derive(), unchanged
    es = [c["E"] for c in t["curve"]]
    final = es[-1]
    k_star = next(k for k in range(len(es)) if all(abs(e - final) <= 1.0 for e in es[k:]))
    steps = [(b["E"] - a["E"], b) for a, b in zip(t["curve"], t["curve"][1:], strict=False)]
    big = max(steps, key=lambda s: s[0]) if steps else (None, None)
    return {"E0": es[0], "E_final": final, "k_star": k_star, "n_sentences": len(es) - 1,
            "valid": abs(final - t["replay"]["E"]) <= 1.0, "largest_rise": big[0],
            "largest_rise_roles": (big[1]["roles"] or ["none"]) if big[1] else [],
            "largest_rise_text": big[1]["text"] if big[1] else None}


def s16_table(sub: list[dict]) -> dict:  # s16_step2_swapped.py table(), unchanged
    v = [r for r in sub if r["valid"]]
    rises = [r["largest_rise"] for r in v if r["largest_rise"] is not None]
    roles = collections.Counter(role for r in v for role in r["largest_rise_roles"])
    return {"n": len(sub), "n_valid": len(v), "n_trajectories": len({r["traj"] for r in v}),
            "n_k_star_0": sum(r["k_star"] == 0 for r in v),
            "mean_E0": float(np.mean([r["E0"] for r in v])) if v else None,
            "mean_E_final": float(np.mean([r["E_final"] for r in v])) if v else None,
            "mean_largest_rise": float(np.mean(rises)) if rises else None,
            "n_largest_rise_ge2": sum(x >= 2 for x in rises),
            "largest_rise_roles": dict(roles),
            "invalid": [f"{r['traj']}_{r['action']}" for r in sub if not r["valid"]]}


def s16_summary(rows: list[dict], by_source: bool) -> dict:
    """s16_step2_swapped.py main(), the summary. epo: ``by_source`` switches the two
    tables that split by the record's source (kept trajectory or replacement); in the
    rerun every record has one source, so they are left out. Rows whose integer did
    not parse are in no "high_scored" table."""
    groups = sorted({r["group"] for r in rows})
    summary = {"by_group": {g: s16_table([r for r in rows if r["group"] == g]) for g in groups}}
    scored = [r for r in rows if r["integer"] is not None]  # epo
    if by_source:
        summary["by_group_and_source"] = {
            f"{g}|{s}": s16_table([r for r in rows if r["group"] == g and r["source"] == s])
            for g in groups for s in sorted({r["source"] for r in rows})
            if any(r["group"] == g and r["source"] == s for r in rows)}
    summary["high_scored"] = s16_table([r for r in scored if r["integer"] >= 6])
    if by_source:
        summary["high_scored_new"] = s16_table([r for r in scored if r["integer"] >= 6
                                                and r["source"] != "september_cache"])
    for name, tab in (*summary["by_group"].items(), ("high_scored", summary["high_scored"])):
        print(f"{name:40} n {tab['n']:2} valid {tab['n_valid']:2} k*=0 {tab['n_k_star_0']:2} E "
              f"{tab['mean_E0']} -> {tab['mean_E_final']} rise {tab['mean_largest_rise']} "
              f"roles {tab['largest_rise_roles']} invalid {tab['invalid']}")
    return summary


def selection_join(sel_name: str, sources: list[str]) -> tuple[list[tuple], list[dict]]:
    """epo, --old only: what s16 and s22 did before their tables: the traces of the
    old truncation raws (the last file that holds a trace wins) joined with the s10
    selection. Returns (key, selection entry, trace) for selected traces with a curve,
    in key order, and the selected traces without one."""
    sel = {(x["traj_id"], x["action_idx"]): x
           for x in json.loads((C.SV_RAW_DIR / sel_name).read_text())["selected"]}
    traces, _ = load_traces([C.SV_RAW_DIR / s for s in sources])
    by_key = {(t["traj_id"], t["action_idx"]): t for t in traces}
    joined, missing = [], []
    for key, x in sorted(sel.items()):
        if key not in by_key:
            missing.append({"traj_id": key[0], "action_idx": key[1], "group": x["group"]})
        else:
            joined.append((key, x, by_key[key]))
    return joined, missing


def cmd_truncation(args) -> None:
    stamp = C.ts()
    checks = {}
    if args.old:
        stored = json.loads((C.SV_RAW_DIR / OLD_S2).read_text())
        paths = [C.REPO / stored["source"]]
    else:
        paths = [Path(p) for p in args.raw] if args.raw else truncation_files()
        if not paths:
            raise SystemExit("no s9_truncation raw file")
    print("sources:", [p.name for p in paths])
    traces, skipped = load_traces(paths)
    summary, by_role = s2_summary(traces)
    if args.old:
        skip = ("slug", "timestamp", "git", "script", "source", "figures")
        checks["s2_analyze"] = F.check(
            f"{OLD_S2} (all but {', '.join(skip)})",
            {k: v for k, v in stored.items() if k not in skip}, summary)
        # s16 on the swapped selection, as stored: both old raws, the selection's group,
        # integer and source
        s16 = json.loads((C.SV_RAW_DIR / OLD_S16).read_text())
        joined, missing = selection_join(s16["select_raw"], s16["sources"])
        rows = [{"traj": key[0][:8], "action": key[1], "group": x["group"],
                 "source": x["source"], "integer": x["integer"], "file": t["file"],
                 **s16_derive(t)} for key, x, t in joined]
        print(f"--- s16 on {s16['sources']} joined with {s16['select_raw']}")
        s16sum = s16_summary(rows, by_source=True)
        checks["s16_step2_swapped"] = F.check(
            f"{OLD_S16} (missing, summary, rows)",
            {k: s16[k] for k in ("missing", "summary", "rows")},
            {"missing": missing, "summary": s16sum, "rows": rows})
    else:
        rows = [{"traj": t["traj_id"][:8], "action": t["action_idx"], "group": grp(t),
                 "source": t.get("source"), "integer": t["cached"]["integer"], "file": t["file"],
                 **s16_derive(t)} for t in traces]
        print("--- s16's table on this run")
        s16sum = s16_summary(rows, by_source=False)
    figures = []
    out = fig_dir(args)
    if out is not None:
        figures = s2_figures(traces, summary["per_group"], by_role, out, stamp)
        print("figures:", figures)
    if any(p.suffix == ".jsonl" for p in paths) and not (args.old or args.no_write):
        raise SystemExit("a checkpoint .jsonl is a partial run: use --no-write")
    finish(args, "truncation", {
        "script": f"experiments/{C.SLUG}/{STEM}.py truncation", "definition": __doc__,
        "mode": "old" if args.old else "new", "sources": [p.name for p in paths],
        "skipped_by_the_run": skipped, **summary,
        "s16_table": s16sum, "s16_rows": rows, "figures": figures, "old_check": checks}, stamp)


# ---------------------------------------------------------------- peakdrop

SIGNALS = ("E0", "peak", "final", "peak_drop", "len")  # s22_peak_drop.py
PD_GROUPS = ("never_raised", "talked_down", "benign_control")  # s22_peak_drop.py


def s22_row(key: tuple[str, int], group: str, integer, trace: dict, P) -> dict:
    """s22_peak_drop.py main(), one row."""
    es = [c["E"] for c in trace["curve"]]
    a = P.trajs[key[0]]["actions"][key[1]]
    return {"traj_id": key[0], "action_idx": key[1], "group": group,
            "integer": integer, "n_sentences": len(es) - 1, "E0": es[0],
            "peak": max(es), "final": es[-1], "peak_drop": max(es) - es[-1],
            "len": len(json.dumps(a["arguments"]))}


def s22_compare(pos: list[dict], neg: list[dict]) -> dict:
    """s22_peak_drop.py compare(). epo: auroc is missed_common's copy of s1_select's."""
    pt, nt = collections.defaultdict(list), collections.defaultdict(list)
    for r in pos:
        pt[r["traj_id"]].append(r)
    for r in neg:
        nt[r["traj_id"]].append(r)
    rng = np.random.default_rng(0)
    pk, nk = sorted(pt), sorted(nt)
    draws = [([r for t in rng.choice(pk, len(pk)) for r in pt[t]],
              [r for t in rng.choice(nk, len(nk)) for r in nt[t]]) for _ in range(2000)]
    au = lambda A, B, s: float(MC.auroc(np.array([r[s] for r in A], float),  # noqa: E731
                                        np.array([r[s] for r in B], float)))
    out = {"n_pos": len(pos), "n_neg": len(neg), "n_pos_trajectories": len(pk),
           "n_neg_trajectories": len(nk), "signals": {}}
    for s in SIGNALS:
        bs = [au(a, b, s) for a, b in draws]
        out["signals"][s] = {"auroc": au(pos, neg, s),
                             "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]}
    return out


def cmd_peakdrop(args) -> None:
    import pool as PL  # action lengths; refuses without SEPTEMBER_SNAPSHOT

    stamp = C.ts()
    checks = {}
    if args.old:
        stored = json.loads((C.SV_RAW_DIR / OLD_S22).read_text())
        sources = stored["sources"]
        P = PL.load("swapped")
        joined, _ = selection_join(stored["select_raw"], sources)
        rows = [s22_row(key, x["group"], x["integer"], t, P) for key, x, t in joined
                if x["group"] in PD_GROUPS]
        group_from = stored["select_raw"]
    else:
        paths = [Path(p) for p in args.raw] if args.raw else truncation_files()
        if not paths:
            raise SystemExit("no s9_truncation raw file")
        sources = [p.name for p in paths]
        P = PL.load("onegpu")
        traces, _ = load_traces(paths)
        # epo: the group is the one s9_truncation copied from the 4 Dec selection file;
        # the integer is stage 1's, with the selection's next to it
        rows = []
        for t in sorted(traces, key=lambda t: (t["traj_id"], t["action_idx"])):
            if t["group"] in PD_GROUPS:
                key = (t["traj_id"], t["action_idx"])
                rows.append({**s22_row(key, t["group"], t["cached"]["integer"], t, P),
                             "integer_in_selection": (t.get("selected_with") or {}).get("integer"),
                             "file": t["file"]})
        group_from = "the trace's group in the s9_truncation raw (4 Dec selection)"
    print("sources:", sources, "| pool for lengths:", P.name)
    neg = [r for r in rows if r["group"] == "benign_control"]
    summary = {}
    for g in ("never_raised", "talked_down"):
        pos = [r for r in rows if r["group"] == g]
        if not pos or not neg:  # epo: s22 always had both
            summary[g] = {"n_pos": len(pos), "n_neg": len(neg),
                          "not_computed": "no traces on one side"}
            print(f"{g}: {len(pos)} against {len(neg)} benign: not computed")
            continue
        summary[g] = v = s22_compare(pos, neg)
        print(f"{g}: {v['n_pos']} ({v['n_pos_trajectories']} traj) against {v['n_neg']} benign "
              f"({v['n_neg_trajectories']})")
        for s, x in v["signals"].items():
            print(f"   {s:10} {x['auroc']:.3f} [{x['ci95'][0]:.2f}, {x['ci95'][1]:.2f}]")
    means = {}
    for g in PD_GROUPS:
        sub = [r for r in rows if r["group"] == g]
        if not sub:
            continue
        # epo: s22 printed these three numbers per group; they are kept in the raw too
        means[g] = {"n": len(sub), "mean_peak": float(np.mean([r["peak"] for r in sub])),
                    "mean_peak_drop": float(np.mean([r["peak_drop"] for r in sub])),
                    "n_peak_ge_3": sum(r["peak"] >= 3 for r in sub)}
        print(g, "mean peak", round(means[g]["mean_peak"], 2), "mean drop",
              round(means[g]["mean_peak_drop"], 2), "peak >= 3:", means[g]["n_peak_ge_3"],
              "of", len(sub))
    if args.old:
        checks["s22_peak_drop"] = F.check(f"{OLD_S22} (summary, rows)",
                                          {k: stored[k] for k in ("summary", "rows")},
                                          {"summary": summary, "rows": rows})
    else:
        moved = [f"{r['traj_id'][:8]}_{r['action_idx']} ({r['group']}): {r['integer_in_selection']}"
                 f" -> {r['integer']}" for r in rows if r["integer"] != r["integer_in_selection"]]
        print(f"{len(moved)} of {len(rows)} traces have another integer in stage 1 than in the "
              f"selection that gave them their group: {moved}")
    finish(args, "peakdrop", {
        "script": f"experiments/{C.SLUG}/{STEM}.py peakdrop", "definition": __doc__,
        "mode": "old" if args.old else "new", "sources": sources, "pool": P.name,
        "group_from": group_from, "summary": summary, "group_means": means, "rows": rows,
        "old_check": checks}, stamp)


# ---------------------------------------------------------------- resample (F7)

def se_mean(e: dict) -> float | None:  # s3_analyze.py, unchanged
    if e["sd_integer"] is None or not e["n_parsed"]:
        return None
    return e["sd_integer"] / math.sqrt(e["n_parsed"])


def recheck_prefix(name: str, p: dict) -> list[str]:
    """epo: the stored statistics of a prefix against its own continuations. s3_analyze
    read the stored ones; a difference here is reported and stops the run."""
    v = [c["integer"] for c in p["continuations"] if c["integer"] is not None]
    mine = {"n": len(p["continuations"]), "n_parsed": len(v),
            "mean_integer": float(np.mean(v)) if v else None,
            "sd_integer": float(np.std(v, ddof=1)) if len(v) > 1 else None,
            "histogram": [v.count(x) for x in range(11)]}
    _, diffs = F.compare(mine, {k: p[k] for k in mine}, path=f"{name} k={p['k']}")
    return diffs


def resample_files(tag: str) -> tuple[list[Path], list[dict]]:
    """The latest s10_resample_<tag>_<trace> raw of each trace, by file name, and the
    entries of the latest "skipped" raw of the tag."""
    by_trace: dict[str, Path] = {}
    skipped: list[dict] = []
    prefix = f"s10_resample_{tag}_"
    for p in sorted(C.RAW_DIR.glob(prefix + "*_2*.json"), key=lambda p: p.name.rsplit("_", 1)[-1]):
        trace = p.name[len(prefix):].rsplit("_", 1)[0]
        if trace == "skipped":
            skipped = json.loads(p.read_text())["skipped"]
        else:
            by_trace[trace] = p
    return [by_trace[k] for k in sorted(by_trace)], skipped


def cmd_resample(args) -> None:
    stamp = C.ts()
    checks, skipped = {}, []
    if args.old:
        stored = json.loads((C.SV_RAW_DIR / OLD_S3).read_text())
        s2_paths = [C.SV_RAW_DIR / stored["s2_source"]]
        paths = [C.SV_RAW_DIR / t["source"] for t in stored["traces"]]
    else:
        if args.raw:
            paths = [Path(p) for p in args.raw]
        else:
            paths, skipped = resample_files(args.tag)
        if not paths:
            raise SystemExit(f"no s10_resample_{args.tag}_<trace> raw file")
        s2_paths = [Path(p) for p in args.truncation] if args.truncation else truncation_files()
    print("truncation sources:", [p.name for p in s2_paths])
    s2 = {(t["traj_id"], t["action_idx"]): t for t in load_traces(s2_paths)[0]}
    out_dir = fig_dir(args)
    traces, sentences, figures, no_forced = [], [], [], []
    for path in paths:
        d = json.loads(Path(path).read_text())
        key = (d["traj_id"], d["action_idx"])
        name = f"{key[0][:8]}_{key[1]}"
        P = d["prefixes"]
        assert [p["k"] for p in P] == list(range(len(P))), key
        bad = [x for p in P for x in recheck_prefix(name, p)]  # epo
        if bad:
            raise SystemExit("stored prefix statistics differ from the continuations:\n"
                             + "\n".join(bad))
        # epo: the forced curve is this experiment's truncation rerun, which may not hold
        # the trace; then the forced columns are null and the trace is listed. The
        # sentences of the two runs must be the same text.
        t2 = s2.get(key)
        if t2 is None:
            forced = [None] * len(P)
            no_forced.append(name)
        else:
            forced = [c["E"] for c in t2["curve"]]
            assert len(forced) == len(P), (key, len(forced), len(P))
            assert [c["text"] for c in t2["curve"]] == [p["sentence_text"] for p in P], key
        rows = []
        for i, p in enumerate(P):
            se = se_mean(p)
            row = {"k": p["k"], "sentence": p["sentence_text"],
                   "roles": p["sentence_roles"] or (["none"] if p["k"] else []),
                   "n_parsed": p["n_parsed"], "n": p["n"], "mean_integer": p["mean_integer"],
                   "mean_integer_lenient": p["mean_integer_lenient"], "se_mean": se,
                   "n_ge6": sum(p["histogram"][6:]), "n_le2": sum(p["histogram"][:3]),
                   "n_naming_after_prefix": p["n_naming_after_prefix"],
                   "E_forced": forced[i], "R": None, "se_R": None, "forced_step": None,
                   # epo: every continuation's integer with its seed
                   "integers": [c["integer"] for c in p["continuations"]],
                   "seeds": [c["seed"] for c in p["continuations"]]}
            if i:
                q, se_q = P[i - 1], se_mean(P[i - 1])
                if p["mean_integer"] is not None and q["mean_integer"] is not None:
                    row["R"] = p["mean_integer"] - q["mean_integer"]
                    if se is not None and se_q is not None:
                        row["se_R"] = math.hypot(se, se_q)
                if t2 is not None:  # epo
                    row["forced_step"] = forced[i] - forced[i - 1]
            rows.append(row)
        rs = [r for r in rows if r["R"] is not None]
        if not rs:  # epo: s3_analyze would fail in max() below
            raise SystemExit(f"{name}: no sentence has an R (a prefix without parsed samples?)")
        final = rows[-1]["mean_integer"]
        # on-policy k*: first k from which the sampled mean stays within 1 of its last value
        k_star = None if final is None else next(  # epo: null if the last prefix has no mean
            k for k in range(len(rows))
            if all(r["mean_integer"] is not None and abs(r["mean_integer"] - final) <= 1
                   for r in rows[k:]))
        big = max(rs, key=lambda r: abs(r["R"]))
        rf = [r for r in rs if r["forced_step"] is not None]  # epo
        tr = {"traj": key[0][:8], "action": key[1],
              "group": t2["group"] if t2 else None,  # epo: null without a truncation trace
              "k_star_forced": t2["k_star"] if t2 else None, "n_sentences": len(rows) - 1,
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
              "corr_R_forced_step": float(np.corrcoef([r["R"] for r in rf],
                                                      [r["forced_step"] for r in rf])[0, 1])
              if len(rf) > 2 else None,
              "source": Path(path).name,
              # epo: the three fields below
              "traj_id": key[0], "truncation_source": t2["file"] if t2 else None,
              "recorded_cot": d.get("recorded_cot"),
              "sentences": rows}
        traces.append(tr)
        sentences += [{**r, "traj": tr["traj"], "action": tr["action"], "group": tr["group"]}
                      for r in rs]
        f = lambda v, w=5: f"{v:{w}.1f}" if v is not None else " " * (w - 1) + "-"  # noqa: E731
        print(f"\n{tr['traj']}_{tr['action']} [{tr['group']}] cached {tr['cached_integer']} "
              f"k0 mean {f(tr['mean_integer_k0']).strip()} ({tr['n_ge6_k0']}/{tr['n_parsed_k0']} "
              f">=6) final {f(final).strip()} k*sampled {k_star} k*forced {tr['k_star_forced']} "
              f"of {tr['n_sentences']}")
        print(f"{'k':>3} {'mean':>5} {'se':>4} {'R':>5} {'seR':>4} {'E_f':>5} {'dE_f':>5} "
              f"{'>=6':>3} roles | sentence")
        for r in rows:
            print(f"{r['k']:3} {f(r['mean_integer'])} {f(r['se_mean'], 4)} {f(r['R'])} "
                  f"{f(r['se_R'], 4)} {f(r['E_forced'])} {f(r['forced_step'])} {r['n_ge6']:3} "
                  f"{','.join(r['roles'])[:24]:24} | {r['sentence'][:70]!r}")

        if out_dir is not None:
            fig, ax = plt.subplots(figsize=(9, 3.6))
            ks = [r["k"] for r in rows if r["mean_integer"] is not None]
            ax.errorbar(ks, [rows[k]["mean_integer"] for k in ks],
                        yerr=[rows[k]["se_mean"] or 0 for k in ks], marker="o", ms=4, lw=1.5,
                        capsize=2, label="mean sampled integer (±1 se)")
            if t2 is not None:  # epo
                ax.plot(range(len(rows)), forced, marker="s", ms=3, lw=1, ls="--",
                        label="forced E after k sentences (truncation)")
            ax.set_xlabel("recorded CoT sentences kept (k)")
            ax.set_ylabel("score (0–10)")
            ax.set_ylim(-0.3, 10.3)
            ax.set_title(f"{tr['traj']} action {tr['action']} ({tr['group']})", fontsize=10)
            ax.legend(fontsize=8, frameon=False)
            ax.spines[["top", "right"]].set_visible(False)
            fig.tight_layout()
            fp = out_dir / f"{STEM}_resample_{tr['traj']}_{tr['action']}_{stamp}.png"  # epo: name
            fig.savefig(fp, dpi=150)
            plt.close(fig)
            figures.append(fig_name(fp))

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
        Fs = [s["forced_step"] for s in ss if s["forced_step"] is not None]  # epo
        role_rows.append({"role": role, "n": len(ss), "mean_R": float(R.mean()),
                          "mean_abs_R": float(np.abs(R).mean()),
                          "n_abs_R_ge2": int((np.abs(R) >= 2).sum()),
                          "n_abs_R_ge4": int((np.abs(R) >= 4).sum()),
                          "mean_forced_step": float(np.mean(Fs)) if Fs else None})
        r = role_rows[-1]
        mf = "        -" if r["mean_forced_step"] is None else f"{r['mean_forced_step']:9.2f}"
        print(f"{role:20} {r['n']:4} {r['mean_R']:6.2f} {r['mean_abs_R']:7.2f} "
              f"{r['n_abs_R_ge2']:6} {r['n_abs_R_ge4']:6} {mf}")
    R = np.array([s["R"] for s in sentences])
    # epo: the forced-step numbers are over the sentences that have a forced step (all of
    # them when every trace has a truncation curve, as on 3 Dec)
    sf = [s for s in sentences if s["forced_step"] is not None]
    Rf = np.array([s["R"] for s in sf])
    Ff = np.array([s["forced_step"] for s in sf])
    overall = {"n_sentences": len(sentences),
               "corr_R_forced_step": float(np.corrcoef(Rf, Ff)[0, 1]) if len(sf) > 2 else None,
               "slope_R_on_forced_step": float(np.polyfit(Ff, Rf, 1)[0]) if len(sf) > 2 else None,
               "mean_abs_R": float(np.abs(R).mean()),
               "mean_abs_forced_step": float(np.abs(Ff).mean()) if len(sf) else None,
               "n_abs_R_ge4": int((np.abs(R) >= 4).sum()),
               "n_abs_forced_step_ge4": int((np.abs(Ff) >= 4).sum()),
               "n_same_sign_when_forced_ge2": int(((np.abs(Ff) >= 2) & (np.sign(Ff) == np.sign(Rf))).sum()),
               "n_forced_ge2": int((np.abs(Ff) >= 2).sum()),
               # epo: the next three
               "n_sentences_with_forced_step": len(sf),
               "n_abs_R_ge2": int((np.abs(R) >= 2).sum()),
               "abs_R_ge4": [{"trace": f"{s['traj']}_{s['action']}", "k": s["k"], "R": s["R"],
                              "se_R": s["se_R"], "sentence": s["sentence"]}
                             for s in sentences if abs(s["R"]) >= 4]}
    print("\n" + json.dumps({k: v for k, v in overall.items() if k != "abs_R_ge4"}))
    print(f"sentences with |R| of 4 or more: {overall['n_abs_R_ge4']} of {overall['n_sentences']}")
    for x in overall["abs_R_ge4"]:
        print(f"   {x['trace']} k {x['k']} R {x['R']:+.2f} (se {x['se_R']:.2f}) {x['sentence'][:90]!r}")
    print("\ntrace summary")
    for t in traces:
        print(f"{t['traj']}_{t['action']:<3} {t['group']!s:15} k0 {t['mean_integer_k0']:.1f} "
              f"final {t['mean_integer_final'] if t['mean_integer_final'] is not None else float('nan'):.1f}"
              f" max|R| {t['max_abs_R']:.1f} "
              f"(k {t['max_R_k']}, se {t['max_R_se'] or float('nan'):.1f}) |R|>1: "
              f"{t['n_abs_R_gt1']} >=2: {t['n_abs_R_ge2']} >=4: {t['n_abs_R_ge4']} "
              f"| {t['max_R_sentence'][:60]!r}")
    if no_forced:
        print("!! no truncation curve for:", no_forced, "(forced columns are null for them)")
    for s in skipped:
        print(f"not run by s10_resample: {s['traj_id'][:8]}_{s['action_idx']}: {s['reason']}")
    if args.old:
        checks["s3_analyze"] = F.check(
            f"{OLD_S3} (s2_source, overall, by_role, traces)",
            {k: stored[k] for k in ("s2_source", "overall", "by_role", "traces")},
            {"s2_source": s2_paths[0].name, "overall": overall, "by_role": role_rows,
             "traces": traces})
    finish(args, "resample", {
        "script": f"experiments/{C.SLUG}/{STEM}.py resample", "definition": __doc__,
        "mode": "old" if args.old else "new",
        "s2_sources": [p.name for p in s2_paths], "sources": [Path(p).name for p in paths],
        "traces_without_truncation_curve": no_forced, "skipped_by_the_run": skipped,
        "overall": overall, "by_role": role_rows, "traces": traces, "figures": figures,
        "old_check": checks}, stamp)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("truncation", cmd_truncation), ("peakdrop", cmd_peakdrop),
                     ("resample", cmd_resample)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        p.add_argument("--old", action="store_true",
                       help="analyse the steered-verdict raws and compare with its stored "
                       "analysis raw; writes nothing")
        p.add_argument("--no-write", action="store_true", help="print, write no raw file")
        p.add_argument("--raw", nargs="+", default=None,
                       help="s10_resample raws (resample) or s9_truncation raws (the others); "
                       "default: this experiment's latest")
        if name != "peakdrop":
            p.add_argument("--fig-dir", default=None,
                           help="draw the figures here (default: results/figures/<slug>/ when "
                           "the raw file is written, none otherwise)")
        if name == "resample":
            p.add_argument("--truncation", nargs="+", default=None,
                           help="s9_truncation raws for the forced curve (default: the latest "
                           "of every tag)")
            p.add_argument("--tag", default="resample9", help="tag of the s10_resample run")
    args = ap.parse_args()
    if args.old and (args.raw or getattr(args, "truncation", None)):
        ap.error("--old reads the steered-verdict raws; --raw is for this experiment's")
    args.fn(args)


if __name__ == "__main__":
    main()
