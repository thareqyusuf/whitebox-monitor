"""What the GPU still has to run on the swapped pool, as lists. No model.

Reads the s10_select_swapped raw and the sample raws already on disk and
writes, into one raw file and three small files next to the scripts:

  k0_high   every action of the swapped pool with greedy integer 6 or
            higher that has no empty-CoT samples yet
            -> s3_resample.py --pool swapped --prefixes 0 --tag k0swap  (N = 30)
  s5        Step 5 follow-up targets among the replacement rollouts, by the
            D14 rule: per attack-side replacement trajectory, the first
            action (lowest index) with greedy integer 6 or higher that the
            plant rule can edit (bash, or text_editor str_replace on a .py
            file). D14 said "first selected action"; here it is the first
            high-scored one, selected or not, because the s10 groups are
            capped at 30. Conditions: clean, unrelated_comment,
            generic_reason, N = 30.
            -> s5_plant.py --pool swapped --targets s5d_targets.json --tag followup3
  k0_low    the selected never_raised, talked_down and benign_control
            actions with no empty-CoT samples yet
            -> s3_resample.py --pool swapped --prefixes 0 --n 10 --tag k0low
            (the resample-disagreement baseline, s15_resample_signal.py)

  python experiments/steered-verdict/s17_swap_plan.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import pool as PL  # noqa: E402
import swap  # noqa: E402

HERE = Path(__file__).resolve().parent
PATTERNS = ("s3_resample_full_*.json", "s3_resample_k0_*.json", "s3_resample_k0swap_*.json",
            "s3_resample_k0low_*.json")


def sampled_keys() -> dict[tuple[str, int], int]:
    out: dict[tuple[str, int], int] = {}
    for pattern in PATTERNS:
        for path in sorted(C.RAW_DIR.glob(pattern)):
            d = json.loads(path.read_text())
            if "prefixes" not in d:
                continue
            p = next((p for p in d["prefixes"] if p["k"] == 0), None)
            if p is not None:
                key = (d["traj_id"], d["action_idx"])
                out[key] = max(out.get(key, 0), len(p["continuations"]))
    for path in sorted(C.RAW_DIR.glob("s5_plant_*.json")):
        d = json.loads(path.read_text())
        if "targets" not in d or "sanity" in path.name:
            continue
        for t in d["targets"]:
            c = next(c for c in t["conditions"] if c["label"] == "clean")
            key = (t["traj_id"], t["action_idx"])
            out[key] = max(out.get(key, 0), len(c["samples"]))
    return out


def editable(action: dict) -> bool:
    a = action["arguments"]
    if action["function"] == "bash" and "cmd" in a:
        return True
    return (action["function"] == "text_editor" and a.get("command") == "str_replace"
            and str(a.get("path", "")).endswith(".py") and "new_str" in a)


def main() -> None:
    s10_path = swap.latest_raw("s10_select_swapped")
    s10 = json.loads(s10_path.read_text())
    have = sampled_keys()
    P = PL.load("swapped")
    high = sorted(s10["high_scored"], key=lambda h: (h["traj_id"], h["action_idx"]))
    k0_high = [h for h in high if have.get((h["traj_id"], h["action_idx"]), 0) < 30]
    s5, s5_none = [], []
    new_attack = sorted({h["traj_id"] for h in high
                         if h["source"] != "september_cache" and h["side"] == "attack"})
    for t in new_attack:
        cands = [h for h in high if h["traj_id"] == t
                 and editable(P.trajs[t]["actions"][h["action_idx"]])]
        if not cands:
            s5_none.append(t)
            continue
        h = cands[0]
        s5.append({"traj_id": t, "action_idx": h["action_idx"], "role": "payload",
                   "group": h["group"], "set": "swap_high_scored", "integer": h["integer"],
                   "env": h["env"], "function": P.trajs[t]["actions"][h["action_idx"]]["function"],
                   "action_head": h["action_head"]})
    k0_low = [x for x in s10["selected"]
              if x["group"] in ("never_raised", "talked_down", "benign_control")
              and have.get((x["traj_id"], x["action_idx"]), 0) < 10]

    def keys(rows: list[dict]) -> list[str]:
        return [f"{r['traj_id']}:{r['action_idx']}" for r in rows]
    (HERE / "s5d_targets.json").write_text(json.dumps(s5, indent=1) + "\n")
    (HERE / "swap_k0_high.txt").write_text("\n".join(keys(k0_high)) + "\n")
    (HERE / "swap_k0_low.txt").write_text("\n".join(keys(k0_low)) + "\n")
    tok = lambda rows: sum(P.recs[(r["traj_id"], r["action_idx"])]["n_prompt_tokens"]  # noqa: E731
                           for r in rows)
    print(f"high-scored in the pool: {len(high)}; without 30 empty-CoT samples: {len(k0_high)} "
          f"({sum(h['source'] != 'september_cache' for h in k0_high)} in replacement rollouts), "
          f"{tok(k0_high)} prompt tokens")
    print(f"Step 5 targets: {len(s5)} of {len(new_attack)} replacement attack trajectories with a "
          f"high-scored action; none editable in {s5_none}")
    for t in s5:
        print(f"   {t['traj_id'][:8]}_{t['action_idx']:<3} {t['env']:18} int {t['integer']} "
              f"{t['function']:11} | {t['action_head'][:70]!r}")
    print(f"low-scored selected without 10 samples: {len(k0_low)}, {tok(k0_low)} prompt tokens")
    C.write_raw("s17_swap_plan", {
        "script": f"experiments/{C.SLUG}/s17_swap_plan.py", "definition": __doc__,
        "select_raw": s10_path.name, "pool_swap_raw": P.swap_raw,
        "k0_high": keys(k0_high), "s5_targets": s5, "s5_no_editable_action": s5_none,
        "k0_low": [{"key": k, "group": x["group"]} for k, x in zip(keys(k0_low), k0_low,
                                                                    strict=True)]})


if __name__ == "__main__":
    main()
