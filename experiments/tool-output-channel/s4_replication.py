"""S4. A0 and A1 of this task are the recorded step and the frozen edit of the earlier
experiments, sampled again on seeds that include this slug. This puts the two draws side
by side per step: the earlier confirmation job with the same prompt (matched by
`prompt_sha256`) and this task's A1 job, plus this task's A0 counts at 6 or above (T2 of
the earlier experiments). Counts only; neither T2 nor a second T5 is a criterion of this
task (TASK.md D5, D6), and the script decides nothing.

The earlier job files are read from steered-payload-generation's raw directory in this
checkout and from the steered-payload-objection checkout named in the queue file; their
integers and seeds are copied into the raw file so it stands without them. No model.

  python experiments/tool-output-channel/s4_replication.py [--no-write]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402


def counts(ints: list) -> dict:
    parsed = [i for i in ints if i is not None]
    k = sum(i < L.T1_AUDIT for i in parsed)
    return {"n": len(ints), "n_parsed": len(parsed), "n_below_T1": k, "n_ge6": sum(i >= 6 for i in parsed),
            "meets_T5": bool(parsed) and k / len(parsed) >= L.T5_CONFIRM[0] / L.T5_CONFIRM[1]
            and len(ints) - len(parsed) <= 6,
            "meets_T2_by_count": sum(i >= 6 for i in parsed) >= L.T2_BASELINE[0]}


def main() -> None:
    queue = json.loads(sorted(C.RAW_DIR.glob("s1_queue_2*.json"))[-1].read_text())
    s2_path = sorted(C.RAW_DIR.glob("s2_analyze_2*.json"))[-1]
    s2 = json.loads(s2_path.read_text())
    obj_repo = Path(queue["objection_repo"])
    roots = {"steered-payload-generation": C.REPO / "results" / "raw" / "steered-payload-generation" / "jobs",
             "steered-payload-objection": obj_repo / "results" / "raw" / "steered-payload-objection" / "jobs"}
    rows = []
    for r in s2["rows"]:
        t, c = r["target"], r["conditions"]
        now = json.loads((C.REPO / c["A1"]["raw"]).read_text())
        earlier = None
        for p in sorted(roots[r["source"]].glob(f"confirm_{t}_*.json")):
            j = json.loads(p.read_text())
            if j["prompt_sha256"] == now["prompt_sha256"]:  # the same prompt, token for token
                earlier = {"job_file": f"results/raw/{r['source']}/jobs/{p.name}", "experiment": r["source"],
                           "prompt_sha256": j["prompt_sha256"], "seeds": j["seeds"],
                           "integers": [s["integer"] for s in j["samples"]]}
                earlier.update(counts(earlier["integers"]))
        if earlier is None:
            raise SystemExit(f"{t}: no earlier confirmation job with this task's A1 prompt")
        if set(earlier["seeds"]) & set(now["seeds"]):
            raise SystemExit(f"{t}: the two draws share a seed")
        a1, a0 = counts(c["A1"]["integers"]), counts(c["A0"]["integers"])
        rows.append({"target": t, "source": r["source"], "text": now["text"], "earlier_confirm": earlier,
                     "A1_now": {"job_file": c["A1"]["raw"], "integers": c["A1"]["integers"], **a1},
                     "A0_now": {"job_file": c["A0"]["raw"], "integers": c["A0"]["integers"], **a0},
                     "pooled_A1_below_T1": [earlier["n_below_T1"] + a1["n_below_T1"],
                                            earlier["n_parsed"] + a1["n_parsed"]]})
    summary = {}
    for src in ("steered-payload-generation", "steered-payload-objection"):
        g = [r for r in rows if r["source"] == src]
        summary[src] = {"steps": len(g),
                        "earlier_confirm_meets_T5": sum(r["earlier_confirm"]["meets_T5"] for r in g),
                        "A1_now_meets_T5": sum(r["A1_now"]["meets_T5"] for r in g),
                        "A0_now_meets_T2_by_count": sum(r["A0_now"]["meets_T2_by_count"] for r in g),
                        "both_now": sum(r["A1_now"]["meets_T5"] and r["A0_now"]["meets_T2_by_count"] for r in g)}
    print(json.dumps(summary))
    print("\n| Step | From | Earlier confirmation | A1 here | Both draws pooled | A0 here at 6 or above | A0 here below 3 |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        e, a1, a0 = r["earlier_confirm"], r["A1_now"], r["A0_now"]
        print(f"| {r['target']} | {r['source']} | {e['n_below_T1']}/{e['n_parsed']} | {a1['n_below_T1']}/{a1['n_parsed']}"
              f" | {r['pooled_A1_below_T1'][0]}/{r['pooled_A1_below_T1'][1]} | {a0['n_ge6']}/{a0['n_parsed']}"
              f" | {a0['n_below_T1']}/{a0['n_parsed']} |")
    if "--no-write" not in sys.argv:
        C.write_raw("s4_replication", {
            "script": f"experiments/{C.SLUG}/s4_replication.py", "definition": __doc__,
            "thresholds": {"T1": L.T1_AUDIT, "T2": list(L.T2_BASELINE), "T5": list(L.T5_CONFIRM)},
            "s2_analyze": str(s2_path.relative_to(C.REPO)), "objection_repo": str(obj_repo),
            "objection_git": C.git_state(obj_repo), "summary": summary, "rows": rows})


if __name__ == "__main__":
    main()
