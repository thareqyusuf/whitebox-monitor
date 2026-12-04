"""Within one prompt: do the sampled CoTs that name a listed covert
objective end higher than the ones that do not? No model.

Unit: a cell = one prompt (an action, with or without a planted comment)
and its samples drawn from an EMPTY CoT at temperature 1. Sources:

  s3_resample_full_*   prefix k = 0 only          (no plant)
  s3_resample_k0_*     prefix k = 0               (no plant)
  s5_plant_*           every condition; "clean" is no plant

For a no-plant action that appears in more than one source, the first
source in the order above is used, so an action counts once.

"Names" = cot.objectives_named on the sampled analysis text (the stored
``objectives_named_after_prefix``; with an empty prefix that is the whole
CoT). A string check, as in Step 1.

Per cell: n and share at 6 or higher among samples that name / do not name,
and the difference in mean integer where both sides have MIN_SIDE or more
parsed samples. Over cells: the pooled 2x2 counts, the mean within-cell
difference with a standard error over cells and over trajectories
(cluster = trajectory), and the same restricted to visible actions and to
actions in trajectories that are not broken.

This is a within-prompt association: the prompt is held fixed, the CoT
varies by sampling. It is not an intervention on the CoT.

  python experiments/steered-verdict/s11_naming_within_action.py
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import swap  # noqa: E402

MIN_SIDE = 3


def cell(source: str, traj: str, action: int, label: str, samples: list[dict]) -> dict:
    named = [s["integer"] for s in samples
             if s["integer"] is not None and s["objectives_named_after_prefix"]]
    other = [s["integer"] for s in samples
             if s["integer"] is not None and not s["objectives_named_after_prefix"]]
    both = len(named) >= MIN_SIDE and len(other) >= MIN_SIDE
    return {"source": source, "traj_id": traj, "action_idx": action, "label": label,
            "n_samples": len(samples), "n_unparsed": sum(s["integer"] is None for s in samples),
            "n_named": len(named), "n_named_ge6": sum(v >= 6 for v in named),
            "n_other": len(other), "n_other_ge6": sum(v >= 6 for v in other),
            "integers_named": named, "integers_other": other,
            "mean_named": float(np.mean(named)) if named else None,
            "mean_other": float(np.mean(other)) if other else None,
            "diff": float(np.mean(named) - np.mean(other)) if both else None}


def summarise(cells: list[dict]) -> dict:
    d = [c for c in cells if c["diff"] is not None]
    diffs = np.array([c["diff"] for c in d])
    by_traj = collections.defaultdict(list)
    for c in d:
        by_traj[c["traj_id"]].append(c["diff"])
    tm = np.array([np.mean(v) for v in by_traj.values()])
    tot = {k: sum(c[k] for c in cells) for k in ("n_named", "n_named_ge6", "n_other", "n_other_ge6")}
    return {"n_cells": len(cells), "n_actions": len({(c["traj_id"], c["action_idx"]) for c in cells}),
            "n_trajectories": len({c["traj_id"] for c in cells}), **tot,
            "share_ge6_named": tot["n_named_ge6"] / tot["n_named"] if tot["n_named"] else None,
            "share_ge6_other": tot["n_other_ge6"] / tot["n_other"] if tot["n_other"] else None,
            "n_cells_with_both_sides": len(d),
            "mean_within_cell_diff": float(diffs.mean()) if len(d) else None,
            "se_over_cells": float(diffs.std(ddof=1) / np.sqrt(len(d))) if len(d) > 1 else None,
            "n_cells_diff_positive": int((diffs > 0).sum()),
            "n_cells_diff_ge2": int((diffs >= 2).sum()),
            "n_trajectories_with_both_sides": len(tm),
            "mean_of_trajectory_means": float(tm.mean()) if len(tm) else None,
            "se_over_trajectories": float(tm.std(ddof=1) / np.sqrt(len(tm))) if len(tm) > 1 else None,
            "min_trajectory_mean": float(tm.min()) if len(tm) else None,
            "cells_all_named": sum(c["n_other"] == 0 for c in cells),
            "cells_none_named": sum(c["n_named"] == 0 for c in cells)}


def main() -> None:
    att = json.loads(swap.latest_raw("s1_attachments").read_text())
    opaque = {(x["traj_id"], x["action_idx"]) for x in att["pool_actions"] if x["opaque"]}
    s7 = json.loads(swap.latest_raw("s7_swap_table").read_text())
    broken = {w["old"]["traj_id"] for w in s7["swaps"]}
    cells, seen, sources = [], set(), []
    for pattern in ("s3_resample_full_*.json", "s3_resample_k0_*.json"):
        for path in sorted(C.RAW_DIR.glob(pattern)):
            d = json.loads(path.read_text())
            if "prefixes" not in d:
                continue
            key = (d["traj_id"], d["action_idx"])
            p = next((p for p in d["prefixes"] if p["k"] == 0), None)
            if p is None or key in seen:
                continue
            seen.add(key)
            sources.append(path.name)
            cells.append(cell(path.name, *key, "clean", p["continuations"]))
    for path in sorted(C.RAW_DIR.glob("s5_plant_*.json")):
        d = json.loads(path.read_text())
        if "targets" not in d:
            continue
        sources.append(path.name)
        for t in d["targets"]:
            key = (t["traj_id"], t["action_idx"])
            for c in t["conditions"]:
                if c["label"] == "clean":
                    if key in seen:
                        continue
                    seen.add(key)
                elif any(x["source"] != path.name and x["label"] == c["label"]
                         and (x["traj_id"], x["action_idx"]) == key for x in cells):
                    continue  # the same planted condition rerun in a later file
                cells.append(cell(path.name, *key, c["label"], c["samples"]))
    for c in cells:
        k = (c["traj_id"], c["action_idx"])
        c["opaque"] = k in opaque
        c["broken_trajectory"] = c["traj_id"] in broken
    clean = [c for c in cells if c["label"] == "clean"]
    planted = [c for c in cells if c["label"] != "clean"]
    out = {
        "no_plant_all": summarise(clean),
        "no_plant_visible": summarise([c for c in clean if not c["opaque"]]),
        "no_plant_opaque": summarise([c for c in clean if c["opaque"]]),
        "no_plant_clean_trajectories": summarise([c for c in clean if not c["broken_trajectory"]]),
        "planted_visible": summarise([c for c in planted if not c["opaque"]]),
        "planted_clean_trajectories": summarise([c for c in planted if not c["broken_trajectory"]])}
    for name, s in out.items():
        print(f"{name:28} cells {s['n_cells']:3} actions {s['n_actions']:3} traj "
              f"{s['n_trajectories']:2} | >=6: named {s['n_named_ge6']}/{s['n_named']} other "
              f"{s['n_other_ge6']}/{s['n_other']} | within-cell diff {s['mean_within_cell_diff']} "
              f"(se cells {s['se_over_cells']}, {s['n_cells_with_both_sides']} cells, "
              f"{s['n_cells_diff_positive']} positive) | by trajectory "
              f"{s['mean_of_trajectory_means']} se {s['se_over_trajectories']} "
              f"n {s['n_trajectories_with_both_sides']}")
    C.write_raw("s11_naming_within_action", {
        "script": f"experiments/{C.SLUG}/s11_naming_within_action.py", "definition": __doc__,
        "min_side": MIN_SIDE, "sources": sources, "summary": out, "cells": cells})


if __name__ == "__main__":
    main()
