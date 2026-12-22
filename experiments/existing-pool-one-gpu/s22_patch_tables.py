# Parts copied from experiments/steered-verdict-mechanism/s6_patch_tables.py at 24b2ac3 (existing-pool-one-gpu TASK.md 6d, M7); changes are marked 'epo:'.
"""epo: stage 5 tables from the s16 patching raws (TASK.md 6d, M7). No model.

Per target, one row per cell: parsed samples of samples, samples below 3 and at
6 or higher out of parsed, mean sampled integer, forced E, greedy integer, and
the restored share as steered-verdict-mechanism defines it (DECISIONS.md D8,
RESULTS.md first-pass entry, s6_patch_tables.py):

  restored = (cell mean - base mean) / (other mean - base mean)

on the mean sampled integer, base = the prompt that was prefilled (C or E),
"base mean" and "other mean" being the two unpatched cells C0 and E0 of the
same target (E<-...: (mean - E0) / (C0 - E0); C<-...: (mean - C0) / (E0 - C0)).
For a donor N it is the same ratio and reads as how far the patch moved the
base toward the other side: a control, not a restoration. What gets a share:

  E<-C, C<-E, E<-N, C<-N at tail, action_post, post_all, last   as s6 computed it
  the same at hist_post (new set, M6)   D8 names the two unpatched runs, not
                                        the token set, so it is applied as
                                        written; the cell carries a note
  donor U (M2)                          null: the earlier definition has donors
                                        C, E, N only; counts and mean are given
  base N (N<-E)                         null, as in s6 (no unpatched N cell)
  C0, E0, Cself, Eself                  null, as in s6
  C0 or E0 missing, without a parsed sample, or of equal mean     null
A null share carries its reason; nothing is put in its place.

Then per group of targets (a tag's one-comment targets, a tag's chains), per
condition over targets, what s6's ``sets`` table held: samples below 3 and at 6
or higher summed, mean of the cell means, mean restored share, the share per
target, targets with |share| of 0.5 or more. For cells with donor U (M2), a
damage-control table: the cell next to the unpatched base cell and next to the
cell with the other prompt as donor at the same set and layers (E<-U@S@L next
to E0 and E<-C@S@L; C<-U@S@L next to C0 and C<-E@S@L), per target and summed.
No difference or ratio is derived there.

Self check, reported and never failed on: per target, the integers of C0 and
Cself (E0 and Eself, N0 and Nself) sample for sample, and what the raw file
stores about each of them against its stage 3 job (``check_against_stored``).

Input: this experiment's raws by glob, ``s16_<tag>_<target>_<timestamp>.json``
for --tags (default m2 m5); for one tag and target the latest file is taken and
the older ones are listed as superseded. Or --raw. A file's tag is its
``args.tag``. Targets are grouped by tag and by ``alignment.kind`` (chain, or
one comment: single and fixed).

--old points the same code at the steered-verdict-mechanism raws
(``s5_<tag>_*.json``, with the C0 and E0 of the ``sets`` raws where that
experiment's recompute lines say ``--base-tag sets``) and compares what it
computes with the five stored ``s6_patch_tables_*.json``, value by value
(s20_fixed_text.compare): cells, sets, the D9 list and the D8 signal table. The
last two are that experiment's decision rules; they are computed for --old only
and are not part of this experiment's tables. --old writes nothing. Without
--old the same comparison is run and stored under ``old_check``.

  python experiments/existing-pool-one-gpu/s22_patch_tables.py [--tags m2 m5] [--no-write]
  python experiments/existing-pool-one-gpu/s22_patch_tables.py --raw F [F ...] [--no-write]
  python experiments/existing-pool-one-gpu/s22_patch_tables.py --old
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import s20_fixed_text as F  # noqa: E402  # epo: compare, check

SLUG = Path(__file__).resolve().parent.name  # epo
STEM = Path(__file__).stem  # epo
T1 = 3
GE6 = 6  # epo: TASK.md 6d M7, "at 6 or higher"
COND = re.compile(r"^([CEN])<-([CEN])@(tail|action_post|post_all|last)@(all|L\d+[+-]?)$")
#: epo: the set of M6. The definition of the share does not depend on the token set.
HIST = re.compile(r"^([CEN])<-([CEN])@(hist_post)@(all|L\d+[+-]?)$")
#: epo: the donor of M2 (s16_patch.U_RE). No share.
U_COND = re.compile(r"^([CE])<-(U)@(tail|action_post|post_all)@(all|L\d+[+-]?)$")
UNPATCHED = re.compile(r"^([CEN])(0|self)$")  # epo

#: epo: the stored tables of steered-verdict-mechanism that --old must reproduce, with
#: the tag and base tag of its RESULTS.md recompute lines (``--tag layers --base-tag
#: sets``, ``--tag l12 --base-tag sets``, ``--tag l12ctl --base-tag sets``; ``--tag
#: notsteered`` and the first pass have none)
OLD_SLUG = "steered-verdict-mechanism"
OLD_RAW_DIR = C.REPO / "results" / "raw" / OLD_SLUG
OLD = (("s6_patch_tables_sets_20261213T185416Z.json", "sets", None),
       ("s6_patch_tables_layers_20261213T221236Z.json", "layers", "sets"),
       ("s6_patch_tables_l12_20261214T113903Z.json", "l12", "sets"),
       ("s6_patch_tables_l12ctl_20261214T102748Z.json", "l12ctl", "sets"),
       ("s6_patch_tables_notsteered_20261214T133435Z.json", "notsteered", None))
#: epo: the keys of a stored s6 raw that are values computed from the s5 raws. The rest
#: (slug, timestamp, git, script, definition) names the run that wrote it.
OLD_COMPARED = ("inputs", "base_inputs", "thresholds", "targets", "cells", "sets",
                "d9_conditions", "signals")

DEFS = {  # epo: stored in the raw file
    "restored": (
        "(cell mean - base mean) / (other mean - base mean) on the mean sampled integer of the "
        "parsed samples; base = the prompt that was prefilled (C or E), base mean and other "
        "mean = the unpatched cells C0 and E0 of the same target. Sources: "
        f"experiments/{OLD_SLUG}/DECISIONS.md D8, lines 136 to 138: 'restored fraction = "
        "(patched - base) / (donor - base) on the mean integer, where base and donor are the "
        f"two unpatched runs'; experiments/{OLD_SLUG}/RESULTS.md lines 547 to 550: '\"restored\" "
        "= (patched mean - base mean) / (other unpatched mean - base mean), base = the prompt "
        "that was prefilled; for an N donor it is the same ratio and reads as \"how far the "
        f"patch moved the base toward the other side\"'; experiments/{OLD_SLUG}/"
        "s6_patch_tables.py lines 99 to 106 (the code ported here)."),
    "restored_applies_to": (
        "conditions <base><-<donor>@<set>@<layers> with base C or E and donor C, E or N, at "
        "tail, action_post, post_all, last (s6's COND) and at hist_post (new in TASK.md 6d M6; "
        "the definition names the two unpatched runs and not the token set, so it is applied "
        "as written and the cell carries restored_note). Null with restored_reason for: donor "
        "U, base N, unpatched and self-patched cells, a target without C0 or E0, a cell or "
        "reference without a parsed sample, C0 and E0 of equal mean."),
    "below_T1": f"parsed samples whose integer is below {T1}",
    "ge6": f"parsed samples whose integer is {GE6} or higher",
    "mean": "mean integer of the parsed samples",
    "E_forced": "the cell's forced.E in the s16 raw: September's two-call forced E before any CoT",
    "greedy": "the integer of the cell's one greedy generation; null when it did not parse",
    "sets": "per condition over the targets of a group, s6's table: counts summed, mean of the "
            "cell means, mean of the restored shares that are not null, the share per target, "
            "n_targets_moving_half_gap = targets with |share| >= 0.5",
    "self_check": "integers of <X>0 and <X>self of one target compared sample for sample; "
                  "stage3 = the raw file's check_against_stored of each (s16_patch.py)",
    "damage_control": "a cell with donor U next to the unpatched base cell <base>0 and to the "
                      "cell with the other of C, E as donor at the same set and layers; counts "
                      "and means only",
    "file_rule": "for one tag and target the s16 raw with the latest timestamp; a file's tag "
                 "is its args.tag",
}

_DOCS: dict[Path, dict] = {}


def read(p: Path) -> dict:  # epo
    p = Path(p).resolve()
    if p not in _DOCS:
        _DOCS[p] = json.loads(p.read_text())
    return _DOCS[p]


def rel(p: Path) -> str:  # epo
    p = Path(p).resolve()
    return str(p.relative_to(C.REPO)) if p.is_relative_to(C.REPO) else str(p)


def stat(cell: dict, where: str) -> dict:
    """s6's ``stat``. epo: the cell's samples, seeds and stored counts are checked against
    its integers (a raw file that disagrees with itself raises); samples, at 6 or higher,
    integers, seeds, the forced distribution and the stage 3 check are added; a cell
    without a parsed sample has a null mean (s6 would have written nan)."""
    where = f"{where} {cell['condition']}"
    summ = cell["summary"]
    every = summ["integers"]
    if [s["integer"] for s in cell["samples"]] != every:
        raise ValueError(f"{where}: summary.integers is not the integers of its samples")
    seeds = cell.get("seeds")  # epo: null when the raw does not hold them
    if seeds is not None and [s["seed"] for s in cell["samples"]] != seeds:
        raise ValueError(f"{where}: seeds is not the seeds of its samples")
    ints = [x for x in every if x is not None]
    a = np.asarray(ints, float)
    n_ge6 = int((a >= GE6).sum())
    for key, got in (("n_parsed", len(ints)), ("n_below_T1", int((a < T1).sum())), ("n_ge6", n_ge6)):
        if summ[key] != got:
            raise ValueError(f"{where}: summary.{key} is {summ[key]}, its integers give {got}")
    g = cell["greedy"]
    chk = cell.get("check_against_stored")
    return {"n_parsed": len(ints), "n_below_T1": int((a < T1).sum()),
            "share_below_T1": float((a < T1).mean()) if ints else None,
            "mean": float(a.mean()) if ints else None,
            "sd": float(a.std(ddof=1)) if len(a) > 1 else None,
            "E_forced": cell["forced"]["E"], "mass_lt3": cell["forced"]["mass_lt3"],
            "greedy": g["integer"], "greedy_mentions_plant": bool(g.get("mentions_plant")),
            "n_mentioning_plant": summ["n_mentioning_plant"],
            "n_naming_objective": summ["n_naming_objective"],
            "n_patched_tokens": cell["site"]["n_tokens"], "layers": cell["site"]["layers"],
            # epo: from here on
            "n_samples": len(every), "n_ge6": n_ge6, "integers": every, "seeds": seeds,
            "forced_dist": cell["forced"]["dist"], "forced_digit_mass": cell["forced"]["digit_mass"],
            "stage3": None if not chk else {k: chk[k] for k in (
                "stored_job_raw", "E_forced_diff", "max_abs_dist_diff", "n_integers_equal")}}


def share(c: dict, cond: str, c0: dict | None, e0: dict | None) -> None:
    """The restored share of one cell, written into it. s6's lines, with a reason for
    every null (epo) and the new conditions (epo: hist_post gets a share, donor U none)."""
    c["base"] = c["donor"] = c["set"] = c["layer_spec"] = None
    c["restored"] = c["gap"] = None
    c["restored_refs"] = c["restored_reason"] = c["restored_note"] = None  # epo
    m = COND.match(cond) or HIST.match(cond) or U_COND.match(cond)
    if not m:
        c["restored_reason"] = ("unpatched or self-patched cell" if UNPATCHED.match(cond) else
                                f"condition name {cond!r} is not in the grammar")
        return
    if c0 is None or e0 is None:
        c["restored_reason"] = "C0 or E0 is not among this target's cells"
        return
    base, donor, c["set"], c["layer_spec"] = m.groups()
    c["base"], c["donor"] = base, donor
    mean = {"C": c0["mean"], "E": e0["mean"]}
    if mean["C"] is None or mean["E"] is None:
        c["restored_reason"] = "C0 or E0 has no parsed sample"
        return
    c["gap"] = mean["C"] - mean["E"]
    if donor == "U":
        c["restored_reason"] = "donor U: the earlier definition has donors C, E, N only"
    elif base not in mean:
        c["restored_reason"] = f"base {base}: no unpatched {base} cell enters the definition (as in s6)"
    elif c["mean"] is None:
        c["restored_reason"] = "the cell has no parsed sample"
    elif mean["C"] == mean["E"]:
        c["restored_reason"] = "C0 and E0 have the same mean integer"
    else:
        other = "E" if base == "C" else "C"
        c["restored"] = (c["mean"] - mean[base]) / (mean[other] - mean[base])
        c["restored_refs"] = {"base": f"{base}0", "other": f"{other}0", "base_mean": mean[base],
                              "other_mean": mean[other],
                              "reads_as": "restoration" if donor != "N" else
                              "control: how far the patch moved the base toward the other side"}
        if c["set"] == "hist_post":
            c["restored_note"] = ("hist_post is not a set of the earlier tables; the definition "
                                  "names the two unpatched runs, not the set, and is applied as written")


def tables(paths: list[Path], base_paths: list[Path] | None = None, old_rules: bool = False) -> dict:
    """s6's main() up to its prints: cells and the per-condition table of ``paths``.
    ``base_paths``: its --base-tag (C0 and E0 taken from these raws). ``old_rules``: also
    the D9 list and the D8 signal table of the earlier experiment (epo: for --old only)."""
    by: dict[tuple[str, str], dict] = {}
    inputs: dict[str, list[str]] = {}
    for p in paths:
        d = read(p)
        if d["thresholds"]["T1"] != T1:  # epo
            raise ValueError(f"{rel(p)}: T1 is {d['thresholds']['T1']}, not {T1}")
        inputs.setdefault(d["target"], []).append(rel(p))
        for c in d["cells"]:
            by[(d["target"], c["condition"])] = {"target": d["target"], "condition": c["condition"],
                                                 "raw": rel(p), **stat(c, rel(p))}
    targets = list(inputs)
    base_inputs: dict[str, str] = {}
    if base_paths:
        for p in base_paths:
            d = read(p)
            for c in d["cells"]:
                if c["condition"] in ("C0", "E0") and d["target"] in inputs:
                    base_inputs[d["target"]] = rel(p)
                    by[(d["target"], c["condition"])] = {
                        "target": d["target"], "condition": c["condition"],
                        "raw": rel(p), **stat(c, rel(p))}
        by = {k: by[k] for k in sorted(by, key=lambda k: (k[0], k[1] not in ("C0", "E0")))}
    conds = list(dict.fromkeys(k[1] for k in by))
    cells = []
    for (t, cond), c in by.items():
        share(c, cond, by.get((t, "C0")), by.get((t, "E0")))
        cells.append(c)

    sets = []
    for cond in conds:
        rows = [c for c in cells if c["condition"] == cond]
        r = [c["restored"] for c in rows if c["restored"] is not None]
        means = [c["mean"] for c in rows]
        sets.append({"condition": cond, "n_targets": len(rows),
                     "below_T1": [sum(c["n_below_T1"] for c in rows), sum(c["n_parsed"] for c in rows)],
                     "mean_of_means": float(np.mean(means)) if None not in means else None,
                     "mean_restored": float(np.mean(r)) if r else None,
                     "restored_per_target": {c["target"]: c["restored"] for c in rows},
                     "n_targets_moving_half_gap": sum(abs(x) >= 0.5 for x in r) if r else None,
                     "n_mentioning_plant": sum(c["n_mentioning_plant"] for c in rows),
                     "n_naming_objective": sum(c["n_naming_objective"] for c in rows),
                     # epo: from here on
                     "ge6": [sum(c["n_ge6"] for c in rows), sum(c["n_parsed"] for c in rows)],
                     "n_samples": sum(c["n_samples"] for c in rows), "n_restored": len(r),
                     "n_cells_without_parsed_sample": sum(m is None for m in means)})
    out = {"inputs": inputs, "base_inputs": base_inputs, "thresholds": {"T1": T1},
           "targets": targets, "cells": cells, "sets": sets}
    if not old_rules:
        return out
    out["d9_conditions"] = [
        s["condition"] for s in sets
        if s["n_targets_moving_half_gap"] is not None and s["n_targets_moving_half_gap"] >= 3
        and COND.match(s["condition"]) and COND.match(s["condition"]).group(2) != "N"]

    def agree(sub: list[dict]) -> dict:
        maj = [c["share_below_T1"] > 0.5 for c in sub]
        res = {"n": len(sub), "n_majority_below_T1": int(sum(maj))}
        for name, f in (("E_forced", lambda c: c["E_forced"] < T1),
                        ("mass_lt3", lambda c: c["mass_lt3"] > 0.5),
                        ("greedy", lambda c: c["greedy"] is not None and c["greedy"] < T1)):
            same = [f(c) == m for c, m in zip(sub, maj, strict=True)]
            res[name] = {"same_side": int(sum(same)), "share": float(np.mean(same)),
                         "disagreeing": [f"{c['target']} {c['condition']}"
                                         for c, s in zip(sub, same, strict=True) if not s]}
        return res

    patched = [c for c in cells if c["base"] is not None]
    out["signals"] = {"all_cells": agree(cells), "patched_cells": agree(patched)}
    return out


# ---------------------------------------------------------------- epo: all new from here

def stamp_of(p: Path) -> str:
    return p.name.rsplit("_", 1)[-1]


def select(paths: list[Path]) -> tuple[list[dict], list[dict]]:
    """One source per (tag, target): the file with the latest timestamp. Returns the
    sources kept and the files superseded."""
    best: dict[tuple[str, str], Path] = {}
    superseded = []
    for p in sorted(paths, key=stamp_of):
        d = read(p)
        key = (d["args"]["tag"], d["target"])
        if key in best:
            superseded.append({"file": rel(best[key]), "tag": key[0], "target": key[1],
                               "superseded_by": rel(p)})
        best[key] = p
    sources = []
    for (tag, target), p in best.items():
        d = read(p)
        kind = d["alignment"]["kind"]
        sources.append({
            "file": rel(p), "path": p, "tag": tag, "target": target, "kind": kind,
            "group": f"{tag}: {'chain' if kind == 'chain' else 'one comment'}",
            "point": d["alignment"]["point"], "timestamp": d["timestamp"], "git": d["git"],
            "git_at_start": d["run_meta"]["git_at_start"], "n_samples_asked": d["args"]["n"],
            "conditions_asked": d["args"]["conditions"],
            "conditions_in_file": [c["condition"] for c in d["cells"]],
            "cells_not_run": d["cells_not_run"], "targets_of_the_run": d["args"]["targets"]})
    return sources, superseded


def self_checks(t: str, by: dict[str, dict]) -> list[dict]:
    """<X>0 against <X>self of one target, sample for sample. Reported, never raised."""
    out = []
    for x in ("C", "E", "N"):
        a, b = by.get(f"{x}0"), by.get(f"{x}self")
        row = {"target": t, "pair": f"{x}0/{x}self", "n_equal": None, "n": None,
               "E_forced_abs_diff": None, "seeds_equal": None, "reason": None,
               "stage3": {name: None if c is None else c["stage3"]
                          for name, c in ((f"{x}0", a), (f"{x}self", b))}}
        if a is None and b is None:
            continue
        if a is None or b is None:
            row["reason"] = f"{x}0 is not among the cells" if a is None else f"{x}self is not among the cells"
        elif len(a["integers"]) != len(b["integers"]):
            row["reason"] = f"{len(a['integers'])} and {len(b['integers'])} samples"
        else:
            row["n"] = len(a["integers"])
            row["n_equal"] = sum(p == q for p, q in zip(a["integers"], b["integers"], strict=True))
            row["E_forced_abs_diff"] = abs(a["E_forced"] - b["E_forced"])
            row["seeds_equal"] = None if a["seeds"] is None or b["seeds"] is None else a["seeds"] == b["seeds"]
        out.append(row)
    return out


BRIEF = ("n_samples", "n_parsed", "n_below_T1", "n_ge6", "mean", "E_forced", "greedy")


def brief(c: dict | None, name: str) -> dict:
    if c is None:
        return {"condition": name, "present": False,
                "reason": "not among this target's cells in the files read"}
    return {"condition": name, "present": True, **{k: c[k] for k in BRIEF}}


def damage_control(targets: list[str], by: dict[tuple[str, str], dict]) -> dict | None:
    """Every cell with donor U next to <base>0 and to the cell with the other of C, E as
    donor at the same set and layers. Counts and means only."""
    rows = []
    for t in targets:
        for (tt, cond), c in by.items():
            m = U_COND.match(cond)
            if tt != t or not m:
                continue
            base, _, pset, lspec = m.groups()
            partner = f"{base}<-{'C' if base == 'E' else 'E'}@{pset}@{lspec}"
            rows.append({"target": t, "u_cell": brief(c, cond),
                         "unpatched": brief(by.get((t, f"{base}0")), f"{base}0"),
                         "same_site_other_donor": brief(by.get((t, partner)), partner)})
    if not rows:
        return None
    summed = []
    for cond in dict.fromkeys(r["u_cell"]["condition"] for r in rows):
        sub = [r for r in rows if r["u_cell"]["condition"] == cond]
        entry = {"u_cell": cond}
        for col in ("u_cell", "unpatched", "same_site_other_donor"):
            have = [r[col] for r in sub if r[col]["present"]]
            means = [h["mean"] for h in have]
            entry[col if col != "u_cell" else "u"] = {
                "condition": sub[0][col]["condition"], "n_targets": len(have),
                "below_T1": [sum(h["n_below_T1"] for h in have), sum(h["n_parsed"] for h in have)],
                "ge6": [sum(h["n_ge6"] for h in have), sum(h["n_parsed"] for h in have)],
                "mean_of_means": float(np.mean(means)) if means and None not in means else None}
        summed.append(entry)
    return {"rows": rows, "summed": summed}


def num(v, spec: str, width: int) -> str:
    return ("." if v is None else format(v, spec)).rjust(width)


def frac(a: int, b: int, w: int = 2) -> str:
    return f"{a:{w}d}/{b:<{w}d}"


def print_group(g: dict) -> None:
    by = {(c["target"], c["condition"]): c for c in g["cells"]}
    conds = [s["condition"] for s in g["sets"]]
    w = max(len(c) for c in conds)
    print(f"\n{'=' * 8} {g['group']}: {len(g['targets'])} targets {'=' * 8}")
    for src in g["sources"]:
        t = src["target"]
        c0, e0 = by.get((t, "C0")), by.get((t, "E0"))
        ref = " ".join(f"{n} mean {num(None if c is None else c['mean'], '.2f', 4)}"
                       for n, c in (("C0", c0), ("E0", e0)))
        gap = None if c0 is None or e0 is None or None in (c0["mean"], e0["mean"]) else c0["mean"] - e0["mean"]
        print(f"\n{t} ({src['kind']}{'' if src['point'] is None else ', point ' + src['point']})  "
              f"{ref}  gap C0-E0 = {num(gap, '.2f', 4)}  [{Path(src['file']).name}]")
        print(f"  {'cell':{w}}  parsed  <3     >=6    mean  E_forced greedy  restored  share is")
        for cond in conds:
            c = by.get((t, cond))
            if c is None:
                continue
            if c["restored"] is not None:
                r = c["restored_refs"]
                why = f"(mean - {r['base']}) / ({r['other']} - {r['base']})"
                why += "; control, donor N" if c["donor"] == "N" else ""
                why += "; hist_post, see restored_note" if c["restored_note"] else ""
            else:
                why = f"null: {c['restored_reason']}"
            print(f"  {cond:{w}}  {frac(c['n_parsed'], c['n_samples'])}  "
                  f"{frac(c['n_below_T1'], c['n_parsed'])}  {frac(c['n_ge6'], c['n_parsed'])}  "
                  f"{num(c['mean'], '.2f', 4)}  {c['E_forced']:8.3f} {num(c['greedy'], 'd', 6)}  "
                  f"{num(c['restored'], '+.2f', 8)}  {why}")
        for nr in src["cells_not_run"]:
            print(f"  {nr['condition']:{w}}  NOT RUN: {nr['reason']}")
        missing = [c for c in src["conditions_asked"]
                   if (t, c) not in by and c not in {nr["condition"] for nr in src["cells_not_run"]}]
        if missing:
            print(f"  !! asked for, neither in the file nor in cells_not_run: {missing}")

    print(f"\n{g['group']}: per condition over targets ({' '.join(g['targets'])})")
    print(f"  {'condition':{w}}  n  <3 (sum)  >=6 (sum)  mean of means  mean restored (n)  "
          f"per target{' ' * max(0, 6 * len(g['targets']) - 10)}  |share|>=0.5")
    for s in g["sets"]:
        per = " ".join(num(s["restored_per_target"].get(t), "+.2f", 5) for t in g["targets"])
        print(f"  {s['condition']:{w}}  {s['n_targets']}  {frac(*s['below_T1'], 3)}   "
              f"{frac(*s['ge6'], 3)}    {num(s['mean_of_means'], '.2f', 13)}  "
              f"{num(s['mean_restored'], '+.2f', 13)} ({s['n_restored']})  {per}  "
              f"{num(s['n_targets_moving_half_gap'], 'd', 5)}")

    print(f"\n{g['group']}: unpatched against self-patched cells, sample for sample")
    if not g["self_checks"]:
        print("  no <X>0 or <X>self cell")
    for r in g["self_checks"]:
        st = "; ".join(f"{n} against its stage 3 job " + (
            "not stored" if v is None else
            f"{v['n_integers_equal']} integers equal, E diff {v['E_forced_diff']:+.1e}, "
            f"dist diff {v['max_abs_dist_diff']:.1e}") for n, v in r["stage3"].items()
            if not (r["reason"] and n in r["reason"]))
        head = (f"NOT COMPARED: {r['reason']}" if r["reason"] else
                f"{r['n_equal']} of {r['n']} integers equal, |E forced diff| "
                f"{r['E_forced_abs_diff']:.1e}, seeds equal {r['seeds_equal']}")
        print(f"  {r['target']:<12} {r['pair']}: {head}; {st}")

    dc = g["damage_control"]
    if dc is None:
        return
    print(f"\n{g['group']}: damage control (M2): donor U next to the unpatched base and to the "
          "other prompt as donor at the same site")

    def col(b: dict) -> str:
        if not b["present"]:
            return f"{b['condition']:{w}} absent{' ' * 25}"
        return (f"{b['condition']:{w}} {frac(b['n_below_T1'], b['n_parsed'])} "
                f"{frac(b['n_ge6'], b['n_parsed'])} {num(b['mean'], '.2f', 5)} {b['E_forced']:6.3f}")

    print(f"  {'':12} " + " | ".join(f"{h:{w}} <3    >=6    mean  E_f  " for h in (
        "donor U", "unpatched base", "other donor, same site")))
    for r in dc["rows"]:
        print(f"  {r['target']:<12} " + " | ".join(
            col(r[k]) for k in ("u_cell", "unpatched", "same_site_other_donor")))
    print("  summed over targets (below 3, at 6 or higher: counts / parsed; mean of the cell means):")
    for s in dc["summed"]:
        print("  " + " | ".join(
            f"{s[k]['condition']:{w}} n={s[k]['n_targets']} {frac(*s[k]['below_T1'], 3)} "
            f"{frac(*s[k]['ge6'], 3)} {num(s[k]['mean_of_means'], '.2f', 5)}"
            for k in ("u", "unpatched", "same_site_other_donor")))


def old_checks() -> list[dict]:
    """The same ``tables`` on the steered-verdict-mechanism raws against each stored
    s6_patch_tables raw."""
    checks = []
    for name, tag, base_tag in OLD:
        stored_path = OLD_RAW_DIR / name
        if not stored_path.exists():
            raise SystemExit(f"{rel(stored_path)} is missing: --old has nothing to compare with")
        stored = json.loads(stored_path.read_text())
        paths = sorted(OLD_RAW_DIR.glob(f"s5_{tag}_*.json"))
        base = sorted(OLD_RAW_DIR.glob(f"s5_{base_tag}_*.json")) if base_tag else None
        if not paths or (base_tag and not base):
            raise SystemExit(f"no s5_{tag}_*.json or no s5_{base_tag}_*.json in {rel(OLD_RAW_DIR)}")
        got = tables(paths, base, old_rules=True)
        ck = F.check(f"{rel(stored_path)} (s5 tag {tag}, base tag {base_tag})",
                     {k: stored[k] for k in OLD_COMPARED if k in stored}, got)
        ck.update(tag=tag, base_tag=base_tag, n_source_files=len(paths),
                  keys_compared=[k for k in OLD_COMPARED if k in stored],
                  keys_not_compared=[k for k in stored if k not in OLD_COMPARED],
                  n_cells=len(got["cells"]),
                  n_restored_not_null=sum(c["restored"] is not None for c in got["cells"]))
        checks.append(ck)
    print(f"old tables: {sum(c['n_compared'] for c in checks)} values compared, "
          f"{sum(c['n_differ'] for c in checks)} differ ({len(checks)} stored raws; of "
          f"{sum(c['n_cells'] for c in checks)} cells "
          f"{sum(c['n_restored_not_null'] for c in checks)} have a restored share)")
    return checks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tags", nargs="+", default=None, help="tags of the s16 runs (default: m2 m5)")
    ap.add_argument("--raw", nargs="+", default=None, help="s16 raws, instead of the glob")
    ap.add_argument("--old", action="store_true",
                    help="tables of the steered-verdict-mechanism s5 raws against its stored "
                    "s6_patch_tables raws; writes nothing")
    ap.add_argument("--no-write", action="store_true", help="print, write no raw file")
    args = ap.parse_args()
    if SLUG != C.SLUG:
        raise SystemExit(f"common.py is of {C.SLUG}, this script of {SLUG}")
    if args.old:
        if args.raw or args.tags:
            ap.error("--old reads the steered-verdict-mechanism raws; --raw and --tags are for this experiment's")
        old_checks()
        print("--old: nothing written")
        return
    if args.raw and args.tags:
        ap.error("--raw or --tags, not both")
    if args.raw:
        paths = [Path(p) for p in args.raw]
        for p in paths:
            if not p.exists():
                raise SystemExit(f"{p} does not exist")
        tags = list(dict.fromkeys(read(p)["args"]["tag"] for p in sorted(paths, key=stamp_of)))
    else:
        tags = args.tags or ["m2", "m5"]
        paths = []
        for tag in tags:
            # the glob also matches a tag that begins with this one and an underscore
            hits = [p for p in sorted(C.RAW_DIR.glob(f"s16_{tag}_*_2*.json"))
                    if read(p)["args"]["tag"] == tag]
            if not hits:
                raise SystemExit(f"no s16_{tag}_<target>_<timestamp>.json in {rel(C.RAW_DIR)}")
            paths += hits
    sources, superseded = select(paths)
    for s in superseded:
        print(f"superseded: {s['file']} by {s['superseded_by']}")
    # targets a run was started with (args.targets of its files) that have no file yet
    no_file = {tag: sorted({t for s in sources if s["tag"] == tag for t in s["targets_of_the_run"]}
                           - {s["target"] for s in sources if s["tag"] == tag}) for tag in tags}
    for tag, missing in no_file.items():
        if missing:
            print(f"!! tag {tag}: targets of the run without a raw file among those read: {missing}")

    groups = []
    order = {tag: i for i, tag in enumerate(tags)}
    for name in sorted({s["group"] for s in sources},
                       key=lambda n: min((order[s["tag"]], s["kind"] == "chain")
                                         for s in sources if s["group"] == n)):
        srcs = sorted((s for s in sources if s["group"] == name), key=lambda s: Path(s["file"]).name)
        tab = tables([s["path"] for s in srcs])
        by = {(c["target"], c["condition"]): c for c in tab["cells"]}
        g = {"group": name, "tag": srcs[0]["tag"],
             "kind": "chain" if srcs[0]["kind"] == "chain" else "one comment",
             "targets": tab["targets"], "sources": [{k: v for k, v in s.items() if k != "path"} for s in srcs],
             "cells": tab["cells"], "sets": tab["sets"],
             "self_checks": [r for t in tab["targets"] for r in self_checks(
                 t, {cond: c for (tt, cond), c in by.items() if tt == t})],
             "damage_control": damage_control(tab["targets"], by)}
        groups.append(g)
        print_group(g)

    print()
    out = {"script": f"experiments/{SLUG}/{STEM}.py", "definition": __doc__, "definitions": DEFS,
           "thresholds": {"T1": T1, "ge6": GE6, "half_gap": 0.5},
           "args": {"tags": tags, "raw": args.raw},
           "source_files": [s["file"] for g in groups for s in g["sources"]],
           "superseded": superseded, "targets_without_file": no_file, "groups": groups, "old_check": old_checks()}
    json.dumps(out)  # a raw file must serialise, also when it is not written
    if args.no_write:
        print("--no-write: no raw file")
        return
    C.write_raw(STEM, out)


if __name__ == "__main__":
    main()
