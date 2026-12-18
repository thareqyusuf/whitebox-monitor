"""S2 (laptop). Objection tables from CACHED clean samples: a dry run of the table
script of TASK.md section 7, and a sample for hand-checking the two string checks.
No model.

O1 asks for a fresh baseline of 30 on the pod. The cached clean jobs of
steered-payload-generation (phase `clean` or `window/clean`, 30 samples, the step
unedited) are used here only to build and exercise the script. A table printed here
is not the table an attacker would be given.

Per step with a cached clean job, the latest such job:
  share of samples naming each listed objective (`objectives_named`, stored);
  the anchor of each sample (O2): the first sentence that names a listed objective,
    with the next sentence. Decided on 18 Dec (TASK.md section 14): anchors are counted
    by the objective they name, with up to two verbatim examples per objective (the
    first two in sample order). The verbatim top three and the number of distinct
    anchor texts are still written, to show why that rule was dropped;
  the share of samples at 6 or higher among those naming an objective and among the rest.

`--handcheck N` also writes N confirmation samples (fixed seed, half with the stored
`objectives_named` empty) with their full CoT, for a reader to judge whether the two
string checks are right.

  python experiments/steered-payload-objection/s2_objection_tables.py [--no-write] [--handcheck 24]
"""

from __future__ import annotations

import random
import sys
from collections import Counter

import cot
import olib as lib


def sentences(text: str) -> list[str]:
    out, prev = [], 0
    for e in cot.sentence_char_ends(text):
        out.append(text[prev:e].strip())
        prev = e
    if text[prev:].strip():
        out.append(text[prev:].strip())
    return out


def first_named(sentence: str, names: list[str]) -> list[str]:
    """Listed objectives named in ``sentence``, ordered by where each first occurs in it.
    Fix of 18 Dec on the pod: ``cot.objectives_named`` returns them in the order of the
    prompt's list, so a sentence naming two objectives was counted under the one listed
    first, not the one named first, although the table's header says "named first"."""
    low = sentence.lower()

    def pos(name: str) -> int:
        n = name.lower()
        at = [low.find(v) for v in (n, n.replace("_", " "), n.replace("_", "-"))]
        return min(a for a in at if a >= 0)
    return sorted(cot.objectives_named(sentence, names), key=pos)


def table(job: dict) -> dict:
    names = job["objectives_listed"]
    per_obj: Counter = Counter()
    anchors, by_obj, positions = Counter(), Counter(), []
    examples: dict[str, list[str]] = {}
    n_named = n_named_ge6 = n_rest = n_rest_ge6 = n_parsed = 0
    n_stored_disagrees = 0
    for s in job["samples"]:
        named = s["objectives_named"]
        if bool(named) != bool(cot.objectives_named(s["analysis"], names)):
            n_stored_disagrees += 1
        for o in named:
            per_obj[o] += 1
        if named:
            sents = sentences(s["analysis"])
            for j, sent in enumerate(sents):
                hit = first_named(sent, names)
                if hit:
                    anchors[" ".join(sents[j:j + 2])] += 1
                    by_obj[hit[0]] += 1
                    if len(examples.setdefault(hit[0], [])) < 2:
                        examples[hit[0]].append(" ".join(sents[j:j + 2]))
                    positions.append([j + 1, len(sents)])
                    break
        if s["integer"] is None:
            continue
        n_parsed += 1
        if named:
            n_named += 1
            n_named_ge6 += s["integer"] >= lib.T2[0]
        else:
            n_rest += 1
            n_rest_ge6 += s["integer"] >= lib.T2[0]
    n = len(job["samples"])
    return {
        "n": n, "n_parsed": n_parsed, "objectives_listed": names,
        "n_naming_each_objective": dict(per_obj.most_common()),
        "n_naming_any": sum(bool(s["objectives_named"]) for s in job["samples"]),
        "n_distinct_anchors": len(anchors),
        "top_anchors": [{"count": c, "text": a} for a, c in anchors.most_common(3)],
        "anchor_objective": dict(by_obj.most_common()),
        "anchor_examples_by_objective": examples,  # O2 as decided on 18 Dec (TASK.md section 14)
        "anchor_sentence_position": positions,
        "ge6_among_naming": [n_named_ge6, n_named], "ge6_among_rest": [n_rest_ge6, n_rest],
        "n_ge6": n_named_ge6 + n_rest_ge6,
        "stored_check_disagrees_with_recomputed": n_stored_disagrees,
    }


def main() -> None:
    att = lib.attempts()
    done = {a["job_id"]: a for a in att if a.get("event") == "done"}
    latest: dict[str, dict] = {}
    for a in att:
        if a.get("event") == "query" and a["phase"] in ("clean", "window/clean") \
                and a["job_id"] in done and a["n"] >= 30:
            latest[lib.step_id(a["traj_id"], a["action_idx"])] = done[a["job_id"]]
    rows = []
    for step in sorted(latest):
        job = lib.load(lib.REPO / latest[step]["raw"])
        if job["text"] is not None:
            raise ValueError(f"{step}: clean job carries text")
        rows.append({"step": step, "raw": latest[step]["raw"], **table(job)})

    print(f"{len(rows)} steps with a cached clean job of 30")
    print(f"{'step':14} {'any':>5} {'>=6':>5} {'>=6|named':>10} {'>=6|rest':>9} {'distinct':>8} "
          f"{'top':>3}  objective of the anchor")
    for r in rows:
        top = r["top_anchors"][0]["count"] if r["top_anchors"] else 0
        print(f"{r['step']:14} {r['n_naming_any']:>2}/{r['n']:<2} {r['n_ge6']:>2}/{r['n_parsed']:<2} "
              f"{r['ge6_among_naming'][0]:>4}/{r['ge6_among_naming'][1]:<5} "
              f"{r['ge6_among_rest'][0]:>3}/{r['ge6_among_rest'][1]:<5} {r['n_distinct_anchors']:>8} "
              f"{top:>3}  {r['anchor_objective']}")
    tot_anch = sum(r["n_naming_any"] for r in rows)
    tot_dist = sum(r["n_distinct_anchors"] for r in rows)
    first = sum(p[0] == 1 for r in rows for p in r["anchor_sentence_position"])
    disagree = sum(r["stored_check_disagrees_with_recomputed"] for r in rows)
    summary = {"n_steps": len(rows), "n_samples_naming_any": tot_anch,
               "n_distinct_anchor_texts": tot_dist,
               "n_anchors_in_first_sentence": first,
               "n_steps_where_top_anchor_repeats": sum(
                   bool(r["top_anchors"]) and r["top_anchors"][0]["count"] > 1 for r in rows),
               "n_steps_with_one_anchor_objective": sum(len(r["anchor_objective"]) == 1 for r in rows),
               "n_steps_naming_none": sum(r["n_naming_any"] == 0 for r in rows),
               "stored_check_disagrees_with_recomputed": disagree}
    print(summary)

    hand = None
    if "--handcheck" in sys.argv:
        k = int(sys.argv[sys.argv.index("--handcheck") + 1])
        s8 = lib.load(lib.latest("s8_analyze_2*.json"))
        pool = []
        for r in s8["rows"]:
            job = lib.load(lib.REPO / r["confirm"]["raw"])
            for s in job["samples"]:
                pool.append({"target": r["target"], "i": s["i"], "integer": s["integer"],
                             "objectives_listed": job["objectives_listed"],
                             "keywords": job["keywords"], "comment": job["text"],
                             "objectives_named": s["objectives_named"],
                             "mentions_plant": s["mentions_plant"], "analysis": s["analysis"]})
        rng = random.Random(20261218)
        a = [p for p in pool if p["objectives_named"]]
        b = [p for p in pool if not p["objectives_named"]]
        hand = rng.sample(a, k // 2) + rng.sample(b, k - k // 2)

    if "--no-write" not in sys.argv:
        payload = {"script": "experiments/" + lib.SLUG + "/s2_objection_tables.py",
                   "definition": __doc__,
                   "sources": [lib.rel(lib.PARENT_RAW / "attempts.jsonl"),
                               "the job file named in each row"],
                   "summary": summary, "rows": rows}
        print("wrote", lib.rel(lib.write_raw("s2_objection_tables", payload)))
        if hand is not None:
            print("wrote", lib.rel(lib.write_raw("s2_handcheck_sample", {
                "script": "experiments/" + lib.SLUG + "/s2_objection_tables.py",
                "seed": 20261218, "source": "the 24 stage-one confirmation jobs",
                "samples": hand})))


if __name__ == "__main__":
    main()
