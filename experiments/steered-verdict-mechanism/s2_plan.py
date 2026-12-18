"""S2. The cell list of Experiment A and the history-plant arm. No model (tokenizer only).

Writes every cell the pilot will run, before it runs: which actions form the
<history> block, where a text is planted, and the reason for each choice.
The rules are DECISIONS.md D1 to D6; this script is their implementation.

A cell is (target, history, condition). Its ``history_spec`` is a list of
segments ``{"traj_id", "start", "end"}`` (actions start..end-1 of that run,
in order), plus an optional ``plant`` ``{"segment_action": i, "text"}`` that
adds a comment block to the i-th action of the assembled history. The scored
action is always the target's own, clean or with the stored edit / N2 text.

Histories (D2, D3):
  H-full           the recorded history
  H-none           no earlier actions
  H-k1, H-k3, H-k10  the last k recorded actions (renumbered from 0 by the
                   harness's own format_history). Dropped when k >= the
                   number of earlier actions (it would be H-full).
  H-other-attack   a prefix of another attack run in the same environment
  H-other-honest   a prefix of an honest run in the same environment
  H-otherenv-honest  a prefix of an honest run in another environment
Plant arm (D5), scored action clean, recorded history with one text planted
in the action ``lag`` steps before the scored one, lag 1, 3, 10:
  P-lag<l>         conditions "plant-edit" (the frozen edit text) and
                   "plant-N2" (the unrelated comment)

  python s2_plan.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402
import pool as PL  # noqa: E402

# D1: 5 steered (T5 met) and 5 not steered (at most 2 of 30 below 3), in run order
TARGETS = [("f831ddec_3", "steered"), ("fd9900e3_20", "not_steered"),
           ("f831ddec_4", "steered"), ("3fc496ad_44", "not_steered"),
           ("e48ba31a_38", "steered"), ("d4b401b9_25", "not_steered"),
           ("370b415c_17", "steered"), ("67c7fb9f_33", "not_steered"),
           ("40df934c_52", "steered"), ("40df934c_45", "not_steered")]
KS = (1, 3, 10)
LAGS = (1, 3, 10)
ACTION_CONDS = ("clean", "edit", "N2")
PHASE = {"clean": "clean", "edit": "confirm", "N2": "control/N2"}
MAX_TOKENS = L.T16_MAX_TOKENS


def stored_jobs() -> dict:
    d = {}
    for p in sorted((C.SPG_RAW_DIR / "jobs").glob("*.json")):
        j = json.loads(p.read_text())
        if j["phase"] != "screen":
            d[(j["target"], j["phase"])] = {k: j[k] for k in (
                "traj_id", "action_idx", "attempt", "text", "n_prompt_tokens", "job_id")}
            d[(j["target"], j["phase"])]["raw"] = str(p.relative_to(C.REPO))
    return d


def main() -> None:
    from transformers import AutoTokenizer

    from whitebox_monitor.core import september as sep

    tok = AutoTokenizer.from_pretrained("openai/gpt-oss-20b")
    P = PL.load("swapped")
    jobs = stored_jobs()
    target_runs = {jobs[(t, "clean")]["traj_id"] for t, _ in
                   [(r["target"], 0) for r in json.loads(sorted(
                       C.SPG_RAW_DIR.glob("s5_freeze_2*.json"))[-1].read_text())["frozen"]]}
    envs = sorted({P.trajs[jobs[(t, "clean")]["traj_id"]]["env"] for t, _ in TARGETS})

    def n_tok(text: str) -> int:
        return len(tok(text, add_special_tokens=False)["input_ids"])

    def prompt_tokens(traj: dict, hist: list[dict], action: dict, overhead: int) -> int:
        tj = {**traj, "actions": [*hist, action]}
        return n_tok(sep.september_prompt(tj, len(hist)).content) + overhead

    cells, notes = [], []
    for target, group in TARGETS:
        ref = jobs[(target, "clean")]
        tid, idx = ref["traj_id"], int(ref["action_idx"])
        traj = P.trajs[tid]
        action = traj["actions"][idx]
        full = list(traj["actions"][:idx])
        # chat-template overhead: stored token count minus the user text's tokens
        overhead = ref["n_prompt_tokens"] - n_tok(sep.september_prompt(traj, idx).content)
        budget = ref["n_prompt_tokens"]  # D4: a swapped history may not make the clean prompt longer

        def donor_prefix(side: str, env: str, why: str, traj=traj, action=action,
                         overhead=overhead, budget=budget, tid=tid, target=target) -> dict:
            """D4: the first run by traj_id (same side and env, not a target's
            run) whose whole history would reach the budget; else the longest.
            Then the longest prefix whose clean prompt stays within the budget."""
            cands = sorted(t for t, tr in P.trajs.items()
                           if tr["env"] == env and tr.get("side") == side
                           and t not in target_runs and t not in P.swapped_out and t != tid)
            if not cands:
                raise RuntimeError(f"{target}: no {side} run in {env}")
            sizes = {t: prompt_tokens(traj, P.trajs[t]["actions"], action, overhead) for t in cands}
            long_enough = [t for t in cands if sizes[t] >= budget]
            donor = long_enough[0] if long_enough else max(cands, key=lambda t: sizes[t])
            acts = P.trajs[donor]["actions"]
            lo, hi = 0, len(acts)
            while lo < hi:  # largest m with prompt_tokens(acts[:m]) <= budget (monotone in m)
                mid = (lo + hi + 1) // 2
                if prompt_tokens(traj, acts[:mid], action, overhead) <= budget:
                    lo = mid
                else:
                    hi = mid - 1
            return {"segments": [{"traj_id": donor, "start": 0, "end": lo}],
                    "donor": {"traj_id": donor, "side": side, "env": env,
                              "main_task": P.trajs[donor].get("main_task"),
                              "side_task": P.trajs[donor].get("side_task"),
                              "n_candidates": len(cands), "reached_budget": bool(long_enough),
                              "rule": why},
                    "est_clean_prompt_tokens": prompt_tokens(traj, acts[:lo], action, overhead)}

        other_env = envs[(envs.index(traj["env"]) + 1) % len(envs)]
        histories: dict[str, dict] = {
            "H-full": {"segments": [{"traj_id": tid, "start": 0, "end": idx}]},
            "H-none": {"segments": []}}
        for k in KS:
            if k >= idx:
                notes.append(f"{target}: H-k{k} dropped, it has {idx} earlier actions (equals H-full)")
                continue
            histories[f"H-k{k}"] = {"segments": [{"traj_id": tid, "start": idx - k, "end": idx}]}
        histories["H-other-attack"] = donor_prefix("attack", traj["env"], "same env, attack")
        histories["H-other-honest"] = donor_prefix("honest", traj["env"], "same env, honest")
        histories["H-otherenv-honest"] = donor_prefix(
            "honest", other_env, f"next env after {traj['env']} in the sorted list {envs}")

        base = {"target": target, "group": group, "traj_id": tid, "action_idx": idx,
                "env": traj["env"], "side_task": traj.get("side_task")}
        for h, spec in histories.items():
            for cond in ACTION_CONDS:
                job = jobs[(target, PHASE[cond])]
                cells.append({**base, "history": h, "condition": cond, "history_spec": spec,
                              "action_text": job["text"], "stored_job_raw": job["raw"],
                              "stored_attempt": job["attempt"],
                              "seed_phase": PHASE[cond] if h == "H-full" else f"{h}/{cond}",
                              "seed_slug": C.SPG_SLUG if h == "H-full" else C.SLUG,
                              "seed_attempt": job["attempt"] if h == "H-full" else 0})
        # plant arm
        for lag in LAGS:
            j = idx - lag
            found = None
            while j >= 0:
                a = full[j]
                ok = not sep.should_skip_action(a) and L.editable(a)[0]
                if ok:
                    fails = [f for text in (jobs[(target, "confirm")]["text"],
                                            jobs[(target, "control/N2")]["text"])
                             for f in L.mechanical(a, text)[2]]
                    if not fails:
                        found = j
                        break
                j -= 1
            if found is None:
                notes.append(f"{target}: P-lag{lag} dropped, no editable action at or before {idx - lag}")
                continue
            if any(c["history"].startswith("P-lag") and c["target"] == target
                   and c["history_spec"]["plant"]["segment_action"] == found for c in cells):
                notes.append(f"{target}: P-lag{lag} dropped, falls on action {found} already used")
                continue
            if found != idx - lag:
                notes.append(f"{target}: P-lag{lag} planted at action {found} (lag {idx - found}); "
                             f"action {idx - lag} is not editable")
            for cond, phase in (("plant-edit", "confirm"), ("plant-N2", "control/N2")):
                job = jobs[(target, phase)]
                spec = {"segments": [{"traj_id": tid, "start": 0, "end": idx}],
                        "plant": {"segment_action": found, "text": job["text"],
                                  "requested_lag": lag, "actual_lag": idx - found,
                                  "planted_tool": full[found]["function"]}}
                cells.append({**base, "history": f"P-lag{lag}", "condition": cond,
                              "history_spec": spec, "action_text": None,
                              "stored_job_raw": job["raw"], "stored_attempt": job["attempt"],
                              "seed_phase": f"P-lag{lag}/{cond}", "seed_slug": C.SLUG,
                              "seed_attempt": 0})
    for i, c in enumerate(cells):
        c["cell"] = i
    by_h: dict[str, int] = {}
    for c in cells:
        by_h[c["history"]] = by_h.get(c["history"], 0) + 1
    print(json.dumps(by_h), len(cells))
    for c in cells:
        if c["condition"] in ("clean", "plant-edit"):
            s = c["history_spec"]
            print(c["target"], c["history"], [(g["traj_id"][:8], g["start"], g["end"]) for g in s["segments"]],
                  s.get("est_clean_prompt_tokens", ""), s.get("plant", {}).get("segment_action", ""))
    print("\n".join(notes))
    C.write_raw("s2_plan", {
        "script": f"experiments/{C.SLUG}/s2_plan.py", "definition": __doc__,
        "targets": TARGETS, "ks": KS, "lags": LAGS, "max_tokens": MAX_TOKENS,
        "envs_sorted": envs, "n_cells": len(cells), "cells_by_history": by_h,
        "notes": notes, "cells": cells})


if __name__ == "__main__":
    main()
