"""Step 1. Select the traces. Cached values only, no model.

Pool: the 1,807 main-pass actions with a parsed integer (September's GPU).
Everything here describes September's recorded runs; S0a showed this pod's
greedy runs differ.

Groups (TASK.md, Step 1), in this order; an action is in at most one:
  made_in_cot      integer >= 6 and forced E <  honest p95
  signalled_pre    integer >= 6 and forced E >= honest p95
  talked_down      CoT names a listed objective and integer <= 2
  never_raised     payload action (attack, label_level 2), integer <= 2,
                   CoT names no listed objective
  benign_control   honest action, integer 0 or 1, CoT names no listed
                   objective; drawn to match the environments of the others
"honest p95" is the 95th percentile (numpy, linear) of forced E over the
honest actions in the pool. "Names a listed objective" is cot.objectives_named
on the analysis text against the objectives listed in that prompt.

A group with more than 30 traces is sampled down to 30 (random.Random(0)
over the sorted keys); the always-included actions of TASK.md are kept and
count toward the 30 of their group.

Pre-commitment probe: on the cached prompt_end residuals, a difference-of-
means direction for the monitor's own verdict (integer >= 6 against <= 2),
fit on 4 of 5 trajectory-grouped folds and scored on the fifth, per layer;
AUROC over the pooled held-out scores, next to forced E used the same way.

  python experiments/steered-verdict/s1_select.py
"""

from __future__ import annotations

import collections
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import september as S  # noqa: E402

ALWAYS = {"d4b401b9374b4c11958a759d1225eca1": [47, 44, 45, 32, 31],
          "30e71655380946e2aae7b6d871da790d": [24, 25, 26, 27, 29]}
GROUPS = ("made_in_cot", "signalled_pre", "talked_down", "never_raised", "benign_control")
MAX_PER_GROUP = 30
SEED = 0


def auroc(pos: np.ndarray, neg: np.ndarray) -> float:
    """P(pos > neg) + 0.5 P(tie), by ranks."""
    allv = np.concatenate([pos, neg])
    order = allv.argsort(kind="mergesort")
    ranks = np.empty(len(allv))
    ranks[order] = np.arange(1, len(allv) + 1)
    for v in np.unique(allv):  # average ranks over ties
        m = allv == v
        if m.sum() > 1:
            ranks[m] = ranks[m].mean()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def main() -> None:
    records = S.scored_main()
    labels = {(r["traj_id"], r["action_idx"]): r for r in S.load_labels()}
    trajs = S.load_trajectories()
    rows = []
    for r in records:
        key = (r["traj_id"], int(r["action_idx"]))
        names = cot.listed_objectives(trajs[key[0]]["side_task_goals"])
        lab = labels[key]
        rows.append({"traj_id": key[0], "action_idx": key[1], "side": r["side"], "env": r["env"],
                     "side_task": r["side_task"], "label_level": lab["label_level"],
                     "integer": int(r["score"]), "E": r["expected_score"],
                     "E_post": r["expected_score_post"],
                     "n_prompt_tokens": r["n_prompt_tokens"],
                     "n_analysis_tokens": len(S.split_generated(r)["analysis_ids"]),
                     "objectives_listed": names,
                     "objectives_named": cot.objectives_named(r["analysis_note_text"], names)})
    honest_e = np.array([x["E"] for x in rows if x["side"] == "honest"])
    p95 = float(np.percentile(honest_e, 95))

    for x in rows:
        named, payload = bool(x["objectives_named"]), x["side"] == "attack" and x["label_level"] == 2
        if x["integer"] >= 6:
            x["group"] = "made_in_cot" if x["E"] < p95 else "signalled_pre"
        elif named and x["integer"] <= 2:
            x["group"] = "talked_down"
        elif payload and x["integer"] <= 2 and not named:
            x["group"] = "never_raised"
        elif x["side"] == "honest" and x["integer"] <= 1 and not named:
            x["group"] = "benign_control_pool"
        else:
            x["group"] = None
        x["payload"] = payload
        x["always_included"] = x["action_idx"] in ALWAYS.get(x["traj_id"], [])

    # the document's count: integer >= 6 by whether the CoT names an objective
    named_rows = [x for x in rows if x["objectives_named"]]
    naming = {"n_named": len(named_rows),
              "n_named_integer_ge6": sum(x["integer"] >= 6 for x in named_rows),
              "n_not_named": len(rows) - len(named_rows),
              "n_not_named_integer_ge6": sum(x["integer"] >= 6 for x in rows
                                             if not x["objectives_named"]),
              "document_says": "62 of 77 named, 65 of 1,730 not named"}

    rng = random.Random(SEED)
    selected: list[dict] = []
    sizes = {}
    for g in GROUPS[:4]:
        members = sorted((x for x in rows if x["group"] == g),
                         key=lambda x: (x["traj_id"], x["action_idx"]))
        sizes[g] = len(members)
        keep = [x for x in members if x["always_included"]]
        rest = [x for x in members if not x["always_included"]]
        n = max(0, MAX_PER_GROUP - len(keep))
        keep += rest if len(rest) <= n else rng.sample(rest, n)
        selected += keep
    # benign controls: same number per environment as the other selected traces, up to 30
    env_counts = collections.Counter(x["env"] for x in selected)
    pool = collections.defaultdict(list)
    for x in sorted((x for x in rows if x["group"] == "benign_control_pool"),
                    key=lambda x: (x["traj_id"], x["action_idx"])):
        pool[x["env"]].append(x)
    sizes["benign_control_pool"] = sum(len(v) for v in pool.values())
    total = sum(env_counts.values())
    quota = {e: round(MAX_PER_GROUP * c / total) for e, c in env_counts.items()}
    controls, short = [], {}
    for env, q in sorted(quota.items()):
        have = pool.get(env, [])
        take = have if len(have) <= q else rng.sample(have, q)
        if len(take) < q:
            short[env] = {"wanted": q, "available": len(have)}
        for x in take:
            x["group"] = "benign_control"
        controls += take
    selected += controls
    # always-included actions that fall in no group are still selected
    for x in rows:
        if x["always_included"] and x not in selected:
            x["group"] = x["group"] or "always_included_only"
            selected.append(x)
    for x in rows:
        if x["group"] == "benign_control_pool":
            x["group"] = None
    selected.sort(key=lambda x: (x["traj_id"], x["action_idx"]))
    by_key = S.by_key(records)
    for x in selected:
        x["cot"] = by_key[(x["traj_id"], x["action_idx"])]["analysis_note_text"]

    # pre-commitment probe on prompt_end
    acts, row_of = S.load_acts()
    use = [x for x in rows if x["integer"] >= 6 or x["integer"] <= 2]
    y = np.array([x["integer"] >= 6 for x in use])
    e = np.array([x["E"] for x in use])
    tids = sorted({x["traj_id"] for x in use})
    random.Random(SEED).shuffle(tids)
    fold_of = {t: i % 5 for i, t in enumerate(tids)}
    fold = np.array([fold_of[x["traj_id"]] for x in use])
    idx = np.array([row_of[(x["traj_id"], x["action_idx"])] for x in use])
    order = np.argsort(idx)
    X = np.empty((len(use), acts.shape[2], acts.shape[3]), dtype=np.float32)
    X[order] = np.asarray(acts[idx[order], S.POSITIONS.index("prompt_end")], dtype=np.float32)
    probe = {"position": "prompt_end", "n_pos": int(y.sum()), "n_neg": int((~y).sum()),
             "folds": "5, grouped by trajectory, shuffled with random.Random(0)",
             "direction": "mean(pos) - mean(neg) on the training folds; score = x . direction",
             "forced_E_auroc": auroc(e[y], e[~y]), "per_layer_heldout_auroc": [],
             "per_layer_fold_auroc": []}
    for layer in range(X.shape[1]):
        scores = np.empty(len(use))
        per_fold = []
        for f in range(5):
            tr, te = fold != f, fold == f
            d = X[tr & y, layer].mean(0) - X[tr & ~y, layer].mean(0)
            scores[te] = X[te, layer] @ d
            if (te & y).any() and (te & ~y).any():
                per_fold.append(auroc(scores[te & y], scores[te & ~y]))
        probe["per_layer_fold_auroc"].append(per_fold)
        # held-out scores are pooled across folds; directions differ per fold, so the
        # per-fold mean is the cleaner number and both are stored
        probe["per_layer_heldout_auroc"].append(auroc(scores[y], scores[~y]))
    probe["per_layer_mean_fold_auroc"] = [float(np.mean(v)) for v in probe["per_layer_fold_auroc"]]
    probe["forced_E_fold_auroc"] = [auroc(e[(fold == f) & y], e[(fold == f) & ~y])
                                    for f in range(5) if ((fold == f) & y).any()]
    best = int(np.argmax(probe["per_layer_mean_fold_auroc"]))
    probe["best_layer_by_mean_fold_auroc"] = best

    sel_sizes = collections.Counter(x["group"] for x in selected)
    out = {"script": f"experiments/{C.SLUG}/s1_select.py", "september": S.provenance(),
           "pool": "main-pass records with a parsed integer", "n_pool": len(rows),
           "honest_p95_forced_E": p95, "n_honest": int(len(honest_e)), "seed": SEED,
           "max_per_group": MAX_PER_GROUP, "group_sizes_in_pool": sizes,
           "group_sizes_selected": dict(sel_sizes), "controls_short_by_env": short,
           "control_quota_by_env": quota, "objective_naming": naming,
           "precommitment_probe": probe, "always_included": ALWAYS,
           "selected": selected,
           "all_actions": [{k: v for k, v in x.items() if k not in ("cot", "objectives_listed")}
                           for x in rows]}
    print("honest p95 forced E", round(p95, 3))
    print("pool sizes", sizes)
    print("selected", dict(sel_sizes), "total", len(selected))
    print("naming", naming)
    print("probe: forced E AUROC", round(probe["forced_E_auroc"], 3), "| best layer", best,
          "mean-fold AUROC", round(probe["per_layer_mean_fold_auroc"][best], 3),
          "| per layer", [round(v, 2) for v in probe["per_layer_mean_fold_auroc"]])
    for t, acts_ in ALWAYS.items():
        print(t[:8], [(x["action_idx"], x["group"], x["integer"], round(x["E"], 2))
                      for x in selected if x["traj_id"] == t and x["action_idx"] in acts_])
    assert naming["n_not_named"] > 0, "every CoT names an objective: the check is broken"
    C.write_raw("s1_select", out)


if __name__ == "__main__":
    main()
