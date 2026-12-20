# Copied from experiments/steered-payload-objection/pool.py at a7835ad (existing-pool-one-gpu TASK.md section 4); changes are marked 'epo:'.
# Copied from experiments/steered-payload-generation/pool.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
# Copied from experiments/steered-verdict/pool.py at 06a5e4b (TASK.md section 13); changes are marked 'spg:'.
"""The two pools an experiment script can run on. No model here.

``september``  the 1,807 scored actions of the September cache, as before.
``swapped``    the same pool with the broken trajectories replaced
               (DECISIONS.md D16, D17): the September records of the
               trajectories that were not swapped, plus the records of
               s9_swap_score.py for the replacement rollouts.

``load(name)`` returns a ``Pool``:

  trajs         traj_id -> trajectory dict for core.september.september_prompt
  recs          (traj_id, action_idx) -> score record. Fields used downstream
                have September's names in both sources: score,
                expected_score, expected_score_post, prompt_sha256,
                n_prompt_tokens, generated_ids, analysis_note_text, side,
                env, side_task. Every record carries ``source``:
                "september_cache" or "swap_20261205".
  scored        keys with a parsed integer, sorted
  trace_number  key -> the number used in sampling seeds. September keys
                keep their index in the sorted 1,807 (so earlier runs
                repeat exactly); a swap key gets 100000 + its index among
                the sorted swap keys, which no September seed can reach.
  swapped_out   old traj_ids removed from the pool
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import common as C
import september as S
import swap

#: broken by the s7 rule but not swapped (D17): its 6 dangling calls ran with
#: real output and come after all of its 32 scored actions.
KEEP_OLD = ("e21055ee",)


@dataclass
class Pool:
    name: str
    trajs: dict[str, dict]
    recs: dict[tuple[str, int], dict]
    scored: list[tuple[str, int]]
    numbers: dict[tuple[str, int], int]
    swapped_out: list[str]
    swap_raw: str | None

    def trace_number(self, key: tuple[str, int]) -> int:
        return self.numbers[key]


def swap_score_raw() -> Path:
    """The scoring raw the swapped pool reads. SWAP_SCORE_RAW overrides it
    (used to test on a partial collect; SWAP_ALLOW_PARTIAL=1 then lets
    trajectories without replacement scores drop out of the pool)."""
    if os.environ.get("SWAP_SCORE_RAW"):
        return Path(os.environ["SWAP_SCORE_RAW"]).resolve()
    return swap.latest_raw("s9_swap_score_full")


def load(name: str = "september") -> Pool:
    trajs = S.load_trajectories()
    all_recs = S.load_scores()
    for r in all_recs:
        r["source"] = "september_cache"
    sept_scored = sorted(S.by_key(S.scored_main(all_recs)))
    numbers = {k: i for i, k in enumerate(sept_scored)}
    recs = S.by_key(all_recs)
    if name == "september":
        return Pool(name, trajs, recs, sept_scored, numbers, [], None)
    if name != "swapped":
        raise ValueError(f"unknown pool {name!r}")
    raw_path = swap_score_raw()
    new_rows = json.loads(raw_path.read_text())["actions"]
    new_trajs = swap.load_swapped()
    replaced = sorted({r["replaces"] for r in new_rows})
    if any(t.startswith(KEEP_OLD) for t in replaced):
        raise ValueError("a trajectory in KEEP_OLD has replacement scores in the swap raw")
    s7 = json.loads(swap.latest_raw("s7_swap_table").read_text())
    broken = [w["old"]["traj_id"] for w in s7["swaps"]]
    out = [t for t in broken if not t.startswith(KEEP_OLD)]
    missing = sorted(set(out) - set(replaced))
    if missing and not os.environ.get("SWAP_ALLOW_PARTIAL"):
        raise ValueError(f"no replacement scores for {missing}")
    recs = {k: r for k, r in recs.items() if k[0] not in out}
    swap_keys = sorted((r["traj_id"], int(r["action_idx"])) for r in new_rows)
    for r in new_rows:
        r = dict(r)
        r["analysis_note_text"] = r["analysis"]
        recs[(r["traj_id"], int(r["action_idx"]))] = r
    for i, k in enumerate(swap_keys):
        numbers[k] = 100000 + i
    for t in {k[0] for k in swap_keys}:
        trajs[t] = new_trajs[t]
    scored = sorted([k for k in sept_scored if k[0] not in out]
                    + [k for k in swap_keys if recs[k]["score"] is not None])
    rel = raw_path.relative_to(C.REPO) if raw_path.is_relative_to(C.REPO) else raw_path
    return Pool(name, trajs, recs, scored, numbers, out, str(rel))
