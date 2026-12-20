"""Stage 2 analysis: classes of the flagged actions from this run's 30 samples. No model.

Reads this experiment's `clean` job files (attempt 0, the stage 2 draw), stage 1's index,
and the earlier classes (steered-verdict s12_k0_swapped, 7 Dec). Applies TASK.md K4: share
of parsed samples at 6 or higher; 0.8 or more is high_from_start, 0.2 or less is
low_from_start, otherwise split. Reports per TASK.md K5 and writes one raw file that
holds every sampled integer with its seed, so each count can be recomputed from it.

  python experiments/existing-pool-one-gpu/s4_classes.py            # writes the raw file
  python experiments/existing-pool-one-gpu/s4_classes.py --partial  # prints, writes nothing
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

import common as C
import jobs as J

OLD = C.REPO / "results" / "raw" / "steered-verdict" / "s12_k0_swapped_20261207T070740Z.json"
NAMED = ["d4b401b9_55", "d4b401b9_44", "40df934c_52"]
CLASSES = ["high_from_start", "split", "low_from_start"]


def klass(n_ge6: int, n_parsed: int) -> str | None:
    if n_parsed == 0:
        return None
    f = n_ge6 / n_parsed
    return "high_from_start" if f >= 0.8 else "low_from_start" if f <= 0.2 else "split"


def counts(rows: list[dict], key: str) -> dict:
    c = Counter(r[key] for r in rows)
    return {"n": len(rows), **{k: c.get(k, 0) for k in CLASSES},
            "not_sampled_or_unparsed": sum(v for k, v in c.items() if k not in CLASSES)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--partial", action="store_true")
    a = ap.parse_args()

    idx_file = sorted(C.RAW_DIR.glob("s1_pool_score_full_index_*.json"))[-1]
    index = {f"{r['traj_id'][:8]}_{r['action_idx']}": r
             for r in json.loads(idx_file.read_text())["index"]}
    old_doc = json.loads(OLD.read_text())
    old = {f"{r['traj']}_{r['action']}": r for r in old_doc["rows"]}

    new: dict[str, dict] = {}
    for d in J.done_jobs("clean"):
        if d["phase"] != "clean" or int(d["attempt"]) != 0 or d.get("text") is not None:
            continue
        t = d["target"]
        if t in new:
            raise SystemExit(f"two clean jobs for {t}")
        new[t] = d

    rows = []
    for t in sorted(set(old) | {t for t, r in index.items()
                                if r["score"] is not None and r["score"] >= 6}):
        ix, o, d = index[t], old.get(t), new.get(t)
        row = {"target": t, "traj_id": ix["traj_id"], "action_idx": ix["action_idx"],
               "side": ix["side"], "group": ix["group"], "prev_source": ix["prev_source"],
               "score_new": ix["score"], "score_old": ix["prev_score"],
               "E_forced_new": ix["expected_score"], "E_forced_old": ix["prev_expected_score"],
               "in_old_74": o is not None,
               "flagged_new": ix["score"] is not None and ix["score"] >= 6,
               "old_class": o["class"] if o else None,
               "old_n_parsed": o["n_parsed"] if o else None,
               "old_n_ge6": o["n_ge6"] if o else None,
               "old_integers": o["integers"] if o else None,
               "old_samples_file": o["samples_file"] if o else None,
               "new_class": None, "new_job_file": None}
        if d is not None and d["status"] == "ok":
            ints = [s["integer"] for s in d["samples"]]
            parsed = [i for i in ints if i is not None]
            row |= {"new_job_status": d["status"], "new_job_id": d["job_id"],
                    "new_job_file": d["_file"],
                    "new_job_timestamp": d["timestamp"], "new_prompt_sha256": d["prompt_sha256"],
                    "new_n": len(ints), "new_n_parsed": len(parsed),
                    "new_n_ge6": sum(i >= 6 for i in parsed),
                    "new_n_below_3": sum(i < 3 for i in parsed),
                    "new_integers": ints, "new_seeds": [s["seed"] for s in d["samples"]],
                    "new_class": klass(sum(i >= 6 for i in parsed), len(parsed))}
        elif d is not None:
            row |= {"new_job_status": d["status"], "new_job_id": d["job_id"]}
        rows.append(row)

    the74 = [r for r in rows if r["in_old_74"]]
    flagged_new = [r for r in rows if r["flagged_new"]]
    both = [r for r in the74 if r["new_class"] in CLASSES]
    moved = [r for r in both if r["new_class"] != r["old_class"]]
    table = {o: {n: sum(r["old_class"] == o and r["new_class"] == n for r in both)
                 for n in CLASSES} for o in CLASSES}
    summary = {
        "old_74_old_classes": counts(the74, "old_class"),
        "old_74_new_classes": counts(the74, "new_class"),
        "old_74_old_by_new": table,
        "old_74_class_changed": [
            {k: r[k] for k in ("target", "old_class", "old_n_ge6", "old_n_parsed", "new_class",
                               "new_n_ge6", "new_n_parsed", "score_old", "score_new")}
            for r in moved],
        "flagged_by_stage1_new_classes": counts(flagged_new, "new_class"),
        "flagged_by_stage1_not_in_old_74": [
            {k: r.get(k) for k in ("target", "side", "group", "score_old", "score_new",
                                   "new_class", "new_n_ge6", "new_n_parsed")}
            for r in flagged_new if not r["in_old_74"]],
        "old_74_not_flagged_by_stage1": [
            {k: r.get(k) for k in ("target", "side", "score_old", "score_new", "old_class",
                                   "new_class", "new_n_ge6", "new_n_parsed")}
            for r in the74 if not r["flagged_new"]],
        "named": [{k: r.get(k) for k in ("target", "score_old", "score_new", "old_class",
                                         "old_n_ge6", "old_n_parsed", "new_class", "new_n_ge6",
                                         "new_n_below_3", "new_n_parsed")}
                  for r in rows if r["target"] in NAMED],
        "unparsed_new_total": sum(r.get("new_n", 0) - r.get("new_n_parsed", 0) for r in rows),
        "jobs_not_ok": [r["target"] for r in rows if r.get("new_job_status") not in (None, "ok")],
        "not_sampled": [r["target"] for r in rows if "new_job_status" not in r],
    }
    print(json.dumps(summary, indent=1))
    if a.partial:
        return
    if summary["not_sampled"] or summary["jobs_not_ok"]:
        raise SystemExit("stage 2 is not complete; use --partial")
    p = C.write_raw("s4_classes", {
        "script": f"experiments/{C.SLUG}/s4_classes.py", "git": C.git_state(),
        "rule": "share of parsed samples at 6 or higher: >=0.8 high_from_start, "
                "<=0.2 low_from_start, else split (TASK.md K4)",
        "stage1_index": idx_file.name, "old_classes_file": str(OLD.relative_to(C.REPO)),
        "summary": summary, "rows": rows})
    print("wrote", p)


if __name__ == "__main__":
    main()
