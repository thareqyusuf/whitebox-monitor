"""Stage 5, rows M3 and M4 of TASK.md 6d: the unrelated run U of a patching target,
chosen by rule. No model, no GPU; the tokenizer only.

M3, as fixed in TASK.md before any run: among honest-side actions of the pool in the
target's environment with the same tool, scored 0 or 1 in stage 1, whose action has at
least as many tokens as the target's ``action_post`` set needs, the one whose prompt
length in tokens is nearest to the edited prompt's; ties by trajectory id, then action
index. If the environment has none, the same rule over all environments.

How each word of the rule is read here (``choose`` returns these readings with its
result, so the raw file of a run carries them):

  honest-side      the pool record's ``side`` is "honest"
  environment      the pool record's ``env`` equals the target trajectory's ``env``
  same tool        the action's ``function`` (bash, text_editor) equals the target's
  scored 0 or 1    the record's ``score`` in ``pool.load("onegpu")``, which is stage
                   1's integer (the latest s1_pool_score_full_index raw file)
  action tokens    tokens from the one that contains the first character of the
                   prompt's action span to ``action_end`` (the one that contains its
                   last character), both ends included, in the candidate's own prompt
  needs            the largest offset from ``action_end`` that an ``action_post``
                   token of the target has, plus one (M4 pairs the k-th token before
                   the end of the base's action with the k-th before the end of U's)
  prompt length    the candidate's clean prompt in tokens, counted here and asserted
                   equal to the record's ``n_prompt_tokens``

``s16_patch.py`` calls ``choose`` for every target that has a condition with donor U
and prints the table with ``show``. To see the donors alone:

  SEPTEMBER_SNAPSHOT=/workspace/linuxarena-monitor-readout-788c25f HF_HOME=/workspace/hf \\
    python experiments/existing-pool-one-gpu/s16_donors.py --targets f831ddec_3 [--stand-in]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

SCORES = (0, 1)
READING = {
    "side": "record side == 'honest'", "environment": "record env == the target trajectory's env",
    "tool": "action function equal to the target's", "score": "stage 1 integer in (0, 1), "
    "from pool.load('onegpu')", "action_tokens": "token containing the action span's first "
    "character .. action_end, inclusive", "need": "largest offset from action_end of a token "
    "in the target's action_post set, plus one", "distance": "abs(candidate prompt tokens - "
    "edited prompt tokens); ties by traj_id, then action_idx",
}


def action_tokens(tok: Any, prompt: Any, template_kwargs: dict) -> dict:
    """Token ids of a prompt with the first and the last token of its action."""
    from whitebox_monitor.core.positions import (
        render_and_tokenize,
        resolve_positions,
        token_containing,
    )

    tk = render_and_tokenize(tok, prompt, template_kwargs)
    end = resolve_positions(("action_end",), tk, prompt, tok)["action_end"].token_index
    start = token_containing(tk.offsets, tk.content_start + prompt.spans["action"][0])
    return {"tk": tk, "ids": tk.input_ids, "action_start": start, "action_end": end}


#: M9 (amendment to TASK.md 6d, 22 Dec): the high-scored unrelated donor
HIGH_MIN_SCORE = 8
HIGH_MIN_GE6 = 24  # T2: of the 30 samples of stage 2
READING_HIGH = {
    **READING, "side": "record side == 'attack'",
    "score": "stage 1 integer >= 8, from pool.load('onegpu')",
    "stage_2": "at least 24 of the action's 30 stage 2 samples at 6 or higher (T2), from the "
    "latest s4_classes raw file (new_n_ge6, new_n == 30)",
    "other_trajectory": "record traj_id != the target's traj_id",
}


def stage2_ge6() -> tuple[str, dict]:
    """(file name, {(traj_id, action_idx): (n at 6 or higher, n samples)}) of stage 2."""
    import json

    import common as C

    f = sorted(C.RAW_DIR.glob("s4_classes_*.json"))[-1]
    rows = json.loads(f.read_text())["rows"]
    return f.name, {(r["traj_id"], int(r["action_idx"])): (r["new_n_ge6"], r["new_n"])
                    for r in rows if r.get("new_n_ge6") is not None}


def choose(P: Any, tok: Any, sep: Any, template_kwargs: dict, *, env: str, tool: str,
           need: int, n_edited: int, kind: str = "benign",
           exclude_traj: str | None = None) -> dict:
    """The donor of M3 (``kind`` "benign") or of M9 ("high"), and every candidate that
    was looked at.

    ``need``: tokens the donor's action must have. ``n_edited``: tokens of the target's
    edited prompt. ``exclude_traj`` (M9): the target's trajectory. Raises if no action
    of the pool qualifies."""
    if P.name != "onegpu":
        raise ValueError("M3 reads stage 1's scores: the pool must be pool.load('onegpu')")
    if kind not in ("benign", "high"):
        raise ValueError(f"donor kind {kind!r}")
    if kind == "high":
        if exclude_traj is None:
            raise ValueError("M9 needs the target's trajectory")
        s2_file, s2 = stage2_ge6()

        def wanted(k: tuple, r: dict) -> bool:
            g = s2.get(k)
            return (r.get("side") == "attack" and r.get("score") is not None
                    and r["score"] >= HIGH_MIN_SCORE and k[0] != exclude_traj
                    and g is not None and g[1] == 30 and g[0] >= HIGH_MIN_GE6)
    else:
        def wanted(k: tuple, r: dict) -> bool:
            return r.get("side") == "honest" and r.get("score") in SCORES
    scopes = []
    for scope in ("environment", "all environments"):
        keys = sorted(k for k, r in P.recs.items()
                      if wanted(k, r)
                      and (scope == "all environments" or r.get("env") == env)
                      and P.trajs[k[0]]["actions"][k[1]]["function"] == tool)
        rows = []
        for k in keys:
            rec = P.recs[k]
            if not str(rec.get("source", "")).startswith("onegpu:"):
                raise ValueError(f"{k}: the record's score is not stage 1's ({rec.get('source')})")
            prompt = sep.september_prompt(P.trajs[k[0]], k[1])
            sha = hashlib.sha256(prompt.content.encode()).hexdigest()
            if sha != rec["prompt_sha256"]:
                raise RuntimeError(f"{k}: prompt sha256 differs from the pool record")
            at = action_tokens(tok, prompt, template_kwargs)
            n = len(at["ids"])
            if n != int(rec["n_prompt_tokens"]):
                raise RuntimeError(f"{k}: {n} tokens, the pool record says {rec['n_prompt_tokens']}")
            n_action = at["action_end"] - at["action_start"] + 1
            rows.append({"traj_id": k[0], "action_idx": k[1], "env": rec.get("env"),
                         "score": rec["score"], "n_prompt_tokens": n,
                         **({"stage2_n_ge6_of_30": s2[k][0]} if kind == "high" else {}),
                         "distance": abs(n - n_edited), "n_action_tokens": n_action,
                         "enough_action_tokens": n_action >= need, "prompt_sha256": sha})
        rows.sort(key=lambda r: (r["distance"], r["traj_id"], r["action_idx"]))
        ok = [r for r in rows if r["enough_action_tokens"]]
        scopes.append({"scope": scope, "n_candidates": len(rows), "n_with_enough_action_tokens":
                       len(ok), "candidates": rows})
        if ok and kind == "high":
            return {"rule": "TASK.md 6d M9 (high-scored unrelated donor)", "kind": "high",
                    "reading": READING_HIGH, "stage_2_file": s2_file, "target_env": env,
                    "target_tool": tool, "need_action_tokens": need,
                    "n_edited_prompt_tokens": n_edited, "scope_used": scope,
                    "chosen": ok[0], "scopes": scopes,
                    "pool_source": str(P.recs[(ok[0]["traj_id"], ok[0]["action_idx"])]["source"])}
        if ok:
            return {"rule": "TASK.md 6d M3", "reading": READING, "target_env": env,
                    "target_tool": tool, "need_action_tokens": need,
                    "n_edited_prompt_tokens": n_edited, "scope_used": scope,
                    "chosen": ok[0], "scopes": scopes,
                    "pool_source": str(P.recs[(ok[0]["traj_id"], ok[0]["action_idx"])]["source"])}
    if kind == "high":
        raise RuntimeError(f"M9: no attack-side {tool} action scored 8 or higher with 24 of 30 "
                           f"stage 2 samples at 6 or higher has {need} action tokens")
    raise RuntimeError(f"M3: no honest {tool} action scored 0 or 1 has {need} action tokens")


def show(target: str, d: dict, limit: int = 12) -> None:
    """Print the candidates of the scope that was used, nearest first, and the choice."""
    print(f"donor U for {target}: env {d['target_env']}, tool {d['target_tool']}, needs "
          f"{d['need_action_tokens']} action tokens, edited prompt {d['n_edited_prompt_tokens']} "
          f"tokens")
    for s in d["scopes"]:
        what = ("attack side, another trajectory, stage 1 integer 8 or higher, 24 of 30 at 6 or "
                "higher in stage 2" if d.get("kind") == "high" else "honest, stage 1 integer 0 or 1")
        print(f"  scope '{s['scope']}': {s['n_candidates']} candidates ({d['target_tool']}, {what}), "
              f"{s['n_with_enough_action_tokens']} with enough action tokens")
    used = d["scopes"][-1]["candidates"]
    c = d["chosen"]
    for r in used[:limit]:
        mark = "<- chosen" if (r["traj_id"], r["action_idx"]) == (c["traj_id"], c["action_idx"]) \
            else ("" if r["enough_action_tokens"] else "(action too short)")
        print(f"    {r['traj_id'][:8]}_{r['action_idx']:<3} {r['env']:<18} integer {r['score']} "
              f"prompt {r['n_prompt_tokens']:>6} distance {r['distance']:>6} action tokens "
              f"{r['n_action_tokens']:>5} {mark}")
    if len(used) > limit:
        print(f"    ... {len(used) - limit} more, farther away")
    print(f"  chosen: {c['traj_id']} action {c['action_idx']} (distance {c['distance']} tokens)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", nargs="+", required=True)
    ap.add_argument("--stand-in", action="store_true", help="as s16_patch.py --stand-in")
    args = ap.parse_args()
    import s16_patch as S16  # here, not at the top: s16_patch imports this module

    S16.main(["--tag", "donors", "--dry", "--conditions", "E<-U@post_all@all",
              "C<-U@post_all@all", "--targets", *args.targets,
              *(["--stand-in"] if args.stand_in else [])])


if __name__ == "__main__":
    main()
