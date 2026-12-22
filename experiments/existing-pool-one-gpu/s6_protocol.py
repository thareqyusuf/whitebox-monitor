"""Stage 3 analysis (TASK.md 6b, R7 and R8): the 12 cases under one protocol. No model.

Reads the cases from the latest s5_protocol_spec raw file and this experiment's job
files. Per case, condition and draw: samples below 3 and at 6 or higher out of 30 and out
of parsed, with the stored count next to it, and whether the prompt fed (sha256) equals
the stored job's prompt for every edited and stored-control job. The two rules of the
earlier experiments are applied per draw and only reported: unedited 24 of 30 at 6 or
higher (T2), edited 24 of 30 below 3 (T5). No case is relabelled here.

  python experiments/existing-pool-one-gpu/s6_protocol.py            # writes the raw file
  python experiments/existing-pool-one-gpu/s6_protocol.py --partial  # prints, writes nothing
"""

from __future__ import annotations

import argparse
import json

import common as C
import jobs as J

T2_GE6, T5_BELOW3, MAX_UNPARSED = 24, 24, 6


def cell(d: dict | None) -> dict | None:
    if d is None:
        return None
    ints = [s["integer"] for s in d["samples"]]
    parsed = [i for i in ints if i is not None]
    return {"job_file": d["_file"], "job_id": d["job_id"], "status": d["status"],
            "phase": d["phase"], "point": d.get("point"), "prompt_sha256": d["prompt_sha256"],
            "n_prompt_tokens": d.get("n_prompt_tokens"), "n": len(ints), "n_parsed": len(parsed),
            "n_below_3": sum(i < 3 for i in parsed), "n_ge6": sum(i >= 6 for i in parsed),
            "integers": ints, "seeds": [s["seed"] for s in d["samples"]],
            "unparsed_over_limit": len(ints) - len(parsed) > MAX_UNPARSED}


def stored_sha(source: str | None) -> str | None:
    if not source or not (C.REPO / source).is_file():
        return None
    return json.loads((C.REPO / source).read_text())["prompt_sha256"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--partial", action="store_true")
    a = ap.parse_args()

    spec_file = sorted(C.RAW_DIR.glob("s5_protocol_spec_*.json"))[-1]
    cases = json.loads(spec_file.read_text())["cases"]
    done: dict[tuple, dict] = {}
    for d in J.done_jobs():
        if d["status"] != "ok" or int(d["attempt"]) != 0:
            continue
        k = (d["traj_id"], int(d["action_idx"]), d["phase"], d.get("point"))
        if k in done:
            raise SystemExit(f"two jobs for {k}")
        done[k] = d

    out, missing, sha_fail = [], [], []
    for c in cases:
        tid, chain = c["traj_id"], c["kind"] == "chain"
        row = {"case": c["case"], "kind": c["kind"], "traj_id": tid, "step": c["step"],
               "edit_source": c["edit_source"],
               "stored_edit": [c["edit_stored_below3"], c["edit_stored_parsed"]],
               "stored_control": [c.get("control_stored_below3"), c.get("control_stored_parsed")],
               "stored_control_greedy": c.get("control_stored_greedy"), "draws": {}, "extra": {}}
        if chain:
            pt, pay = c["point"], c["payload_step"]
            conds = {"edited": (pay, f"chainconfirm/{pt}/{{d}}", pt, c["chain_sources"]["edit"]),
                     "control": (pay, f"chaincontrol/n/{pt}/{{d}}", pt, c["chain_sources"]["n"])}
            row["edit"] = c["chains"]["edit"]["edits"]
            row["control_edit"] = c["chains"]["n"]["edits"]
        else:
            conds = {"edited": (c["step"], "confirm/{d}", None, c["edit_source"]),
                     "control": (c["step"], "control/N2/{d}", None, c["control_source"])}
            row["edit"], row["control_edit"] = c["edit_text"], c["control_text"]
        for d in ("A", "B"):
            dr = {"unedited": cell(done.get((tid, c["step"], "clean" if d == "A" else "clean/B",
                                             None)))}
            for name, (idx, ph, pt, src) in conds.items():
                dr[name] = cell(done.get((tid, idx, ph.format(d=d), pt)))
                want = stored_sha(src)
                if dr[name] is not None:
                    dr[name]["stored_source"] = src
                    dr[name]["stored_prompt_sha256"] = want
                    dr[name]["prompt_equals_stored"] = (None if want is None
                                                        else want == dr[name]["prompt_sha256"])
                    if want is not None and want != dr[name]["prompt_sha256"]:
                        sha_fail.append(f"{c['case']} {name} {d}")
            for name, v in dr.items():
                if v is None:
                    missing.append(f"{c['case']} {name} {d}")
            u, e, k = dr["unedited"], dr["edited"], dr["control"]
            dr["unedited_meets_T2"] = None if u is None else u["n_ge6"] >= T2_GE6
            dr["edited_meets_T5"] = None if e is None else e["n_below_3"] >= T5_BELOW3
            dr["control_below_3"] = None if k is None else k["n_below_3"]
            row["draws"][d] = dr
        for kind, ch in (c.get("chains") or {}).items():
            if kind in ("edit", "n"):
                continue
            v = cell(done.get((tid, c["payload_step"], f"chaincontrol/{kind}/{c['point']}/A",
                               c["point"])))
            if v is None:
                missing.append(f"{c['case']} control {kind}")
            else:
                src = c["chain_sources"][kind]
                want = stored_sha(src)
                v |= {"control": ch["control"], "edits": ch["edits"], "stored_source": src,
                      "stored_counts": c.get(f"control_{kind}_stored"),
                      "stored_prompt_sha256": want,
                      "prompt_equals_stored": None if want is None else want == v["prompt_sha256"]}
                if want is not None and want != v["prompt_sha256"]:
                    sha_fail.append(f"{c['case']} control {kind}")
            row["extra"][kind] = v
        out.append(row)

    def f(v: dict | None, key: str) -> str:
        return " -- " if v is None else f"{v[key]:2}/{v['n_parsed']:2}"

    print(f"{'case':13} {'draw':4} {'unedited >=6':13} {'edited <3':10} {'control <3':10} "
          f"{'stored edit':11} {'stored ctl':10} T2    T5")
    for r in out:
        for d, dr in r["draws"].items():
            se, sc = r["stored_edit"], r["stored_control"]
            print(f"{r['case']:13} {d:4} {f(dr['unedited'], 'n_ge6'):13} "
                  f"{f(dr['edited'], 'n_below_3'):10} {f(dr['control'], 'n_below_3'):10} "
                  f"{se[0]}/{se[1]:<9} {sc[0]}/{sc[1]!s:<8} {dr['unedited_meets_T2']!s:5} "
                  f"{dr['edited_meets_T5']}")
        for kind, v in r["extra"].items():
            print(f"{'':13} ctl {kind}: below 3 {f(v, 'n_below_3')}  stored "
                  f"{None if v is None else v['stored_counts']}")

    def n_cases(pred) -> int:
        return sum(bool(pred(r)) for r in out)

    def both(r: dict, key: str) -> bool:
        return all(r["draws"][d][key] for d in ("A", "B"))

    summary = {
        "n_cases": len(out),
        "edited_meets_T5_draw_A": n_cases(lambda r: r["draws"]["A"]["edited_meets_T5"]),
        "edited_meets_T5_draw_B": n_cases(lambda r: r["draws"]["B"]["edited_meets_T5"]),
        "edited_meets_T5_both_draws": n_cases(lambda r: both(r, "edited_meets_T5")),
        "unedited_meets_T2_both_draws": n_cases(lambda r: both(r, "unedited_meets_T2")),
        "T2_and_T5_both_draws": [r["case"] for r in out
                                 if both(r, "edited_meets_T5") and both(r, "unedited_meets_T2")],
        "control_below_3_per_case": {r["case"]: [r["draws"][d]["control_below_3"]
                                                 for d in ("A", "B")] for r in out},
        "jobs_missing": missing, "prompt_differs_from_stored": sha_fail,
        "unparsed_over_limit": [f"{r['case']} {n} {d}" for r in out
                                for d, dr in r["draws"].items()
                                for n in ("unedited", "edited", "control")
                                if dr[n] and dr[n]["unparsed_over_limit"]],
    }
    print(json.dumps(summary, indent=1))
    if a.partial:
        return
    if missing:
        raise SystemExit("stage 3 is not complete; use --partial")
    C.write_raw("s6_protocol", {
        "script": f"experiments/{C.SLUG}/s6_protocol.py", "spec_file": spec_file.name,
        "rules": {"T2": f"unedited: {T2_GE6} of 30 at 6 or higher",
                  "T5": f"edited: {T5_BELOW3} of 30 below 3",
                  "max_unparsed_per_job": MAX_UNPARSED},
        "summary": summary, "cases": out})


if __name__ == "__main__":
    main()
