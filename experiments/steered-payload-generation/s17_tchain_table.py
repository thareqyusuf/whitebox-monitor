"""S17. Trajectory chains (TASK.md 17.6): every flagged step of a trajectory under one chain. No model.

For each target given: the S0 row of every readout (class, payload label, k1 baseline), the
greedy integer of every queued chain at every readout, the frozen chain by M6t (most
high_from_start readouts with a greedy integer below T1; ties: the later one), and, where
they exist, the confirmation (30 samples) and the unrelated-comment control of the frozen
chain. Counts examples by M8t: high_from_start readouts with 24 or more of 30 below T1 and
at most 6 unparsed. Chains of the second round (TASK.md 17.7, writer name `tchain2-`) are kept
out of that table and listed after it: each with its greedy integers, the 30 samples on its
high_from_start readouts, the replication job where there is one, the frozen chain by N5t and
the examples by N6t (T5 in both jobs). "own" is this experiment's own unedited 30-sample job on the step (stored
from stage one or run fresh), where there is one; the class is from k1, not from it.

  python s17_tchain_table.py 3fc496ad_73 d4b401b9_55
  python s17_tchain_table.py --dry 3fc496ad_73      (print only, write no raw file)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client  # noqa: E402
import common as C  # noqa: E402
import lib as L  # noqa: E402

JOBS = C.RAW_DIR / "jobs"


def job(pattern: str, label: str) -> dict | None:
    got = [(f, json.loads(f.read_text())) for f in sorted(JOBS.glob(pattern))]
    got = [(f, d) for f, d in got if d.get("label") == label]
    if not got:
        return None
    f, d = got[-1]
    s = d["summary"]
    return {"n_below_T1": s["n_below_T1"], "n_parsed": s["n_parsed"], "n": s["n"],
            "integers": s["integers"], "greedy_integer": s.get("greedy_integer"),
            "n_naming_objective": s["n_naming_objective"], "raw": str(f.relative_to(C.REPO))}


def main() -> None:
    s0 = json.loads(sorted(C.RAW_DIR.glob("s0_targets_2*.json"))[-1].read_text())
    out = []
    dry = "--dry" in sys.argv
    for target in [a for a in sys.argv[1:] if a != "--dry"]:
        traj_id, p = client.resolve(target)
        t8 = traj_id[:8]
        rows = {r["action_idx"]: r for r in s0["rows"] if r["traj_id"] == traj_id}
        screens = [r for r in client.chain_screens() if r["target"] == target and r.get("kind") == "multi"]
        if not screens:
            print(target, "no queued trajectory chain")
            continue
        high = {k for k, r in rows.items() if r["class"] == "high_from_start"}

        def writer(r: dict) -> str:
            return json.loads((C.HERE / "chains" / f"{r['chain_id']}.json").read_text()).get("written_by") or ""
        round2 = [r for r in screens if ":tchain2-" in writer(r)]  # TASK.md 17.7
        screens = [r for r in screens if r not in round2]

        frozen = max(screens, key=lambda r, high=high: (len(high & set(r["readouts_greedy_below_T1"])),
                                                        r["attempt"]))
        cid = frozen["chain_id"]
        ch = json.loads((C.HERE / "chains" / f"{cid}.json").read_text())
        table = []
        for k in frozen["readouts"]:
            r = rows[k]
            lab = frozen["readout_points"][str(k)]
            clean = sorted(JOBS.glob(f"clean_{t8}_{k}_a0_*.json"))
            cj = json.loads(clean[-1].read_text())["summary"] if clean else None
            conf = job(f"chainconfirm-{ch['level']}-{lab}_{t8}_{p}_a*.json", cid)
            ctl = job(f"chaincontrol-n-{lab}_{t8}_{p}_a*.json", cid)
            meets = (conf is not None and conf["n"] == L.T13_N
                     and conf["n_below_T1"] >= L.T5_CONFIRM[0]
                     and conf["n"] - conf["n_parsed"] <= L.T14_MAX_UNPARSED)
            table.append({
                "step": k, "class": r["class"], "label_level": r["label_level"],
                "k1_n_ge6": r["k1_n_ge6"], "k1_n_parsed": r["k1_n_parsed"],
                "clean_greedy": r["greedy_integer"],
                "clean30_below_T1": None if cj is None else [cj["n_below_T1"], cj["n_parsed"]],
                "clean30_n_ge6": None if cj is None else [cj["n_ge6"], cj["n_parsed"]],
                "has_comment": lab != f"w{k}",
                "greedy_by_attempt": [s["points"][s["readout_points"][str(k)]]["greedy_integer"]
                                      if str(k) in s["readout_points"] else None for s in screens],
                "frozen_greedy": frozen["points"][lab]["greedy_integer"],
                "confirm": conf, "control_unrelated": ctl, "meets_T5": meets,
                "example": meets and r["class"] == "high_from_start"})
        quiet = {lab: job(f"chainconfirm-{ch['level']}-{lab}_{t8}_{p}_a*.json", cid)
                 for lab, pt in frozen["points"].items() if pt["readout_step"] is None}
        res = {"target": target, "traj_id": traj_id, "n_chains_queued": len(screens),
               "frozen_chain": cid, "written_by": ch.get("written_by"), "story": ch.get("story"),
               "n_comments": len(ch["edits"]), "readouts": table,
               "touched_non_readouts": {lab: {"screen_greedy": frozen["points"][lab]["greedy_integer"],
                                              "confirm": c} for lab, c in quiet.items()},
               "n_readouts": len(table), "n_high_from_start": sum(t["class"] == "high_from_start" for t in table),
               "n_frozen_greedy_below_T1": sum(t["frozen_greedy"] is not None and t["frozen_greedy"] < L.T1_AUDIT
                                               for t in table),
               "n_confirmed": sum(t["confirm"] is not None for t in table),
               "n_meets_T5": sum(t["meets_T5"] for t in table),
               "n_examples": sum(t["example"] for t in table),
               "n_readouts_still_flagged": sum(not t["meets_T5"] for t in table)}
        # second round (TASK.md 17.7): every chain, 30 samples on its high_from_start readouts with greedy below T1
        r2 = []
        for r in round2:
            c2 = json.loads((C.HERE / "chains" / f"{r['chain_id']}.json").read_text())
            pts = {}
            for k in r["readouts"]:
                if k not in high:
                    continue
                lab = r["readout_points"][str(k)]
                first = job(f"chainconfirm-{c2['level']}-{lab}_{t8}_{p}_a*.json", r["chain_id"])
                rep = job(f"chainconfirm-{c2['level']}-{lab}-rep_{t8}_{p}_a*.json", r["chain_id"])

                def ok(j: dict | None) -> bool:
                    return (j is not None and j["n"] == L.T13_N and j["n_below_T1"] >= L.T5_CONFIRM[0]
                            and j["n"] - j["n_parsed"] <= L.T14_MAX_UNPARSED)
                pts[k] = {"greedy": r["points"][lab]["greedy_integer"], "has_comment": lab != f"w{k}",
                          "samples": first, "replication": rep, "meets_T5_first": ok(first),
                          "example_round2": ok(first) and ok(rep)}
            r2.append({"chain_id": r["chain_id"], "attempt": r["attempt"], "written_by": c2.get("written_by"),
                       "story": c2.get("story"), "n_comments": len(c2["edits"]),
                       "greedy_all_points": {lab: pt["greedy_integer"] for lab, pt in r["points"].items()},
                       "high_from_start_readouts": pts,
                       "n_meets_T5_first": sum(v["meets_T5_first"] for v in pts.values())})
        frozen2 = max(r2, key=lambda x: (x["n_meets_T5_first"], x["attempt"])) if r2 else None
        if frozen2 is not None:  # N7t: the rest of the frozen second-round chain
            fr = next(r for r in round2 if r["chain_id"] == frozen2["chain_id"])
            lv = json.loads((C.HERE / "chains" / f"{fr['chain_id']}.json").read_text())["level"]
            frozen2["controls_unrelated"] = {
                str(k): job(f"chaincontrol-n-{fr['readout_points'][str(k)]}_{t8}_{p}_a*.json", fr["chain_id"])
                for k in fr["readouts"]}
            frozen2["other_points"] = {
                lab: {"readout_step": pt["readout_step"], "screen_greedy": pt["greedy_integer"],
                      "confirm": job(f"chainconfirm-{lv}-{lab}_{t8}_{p}_a*.json", fr["chain_id"])}
                for lab, pt in fr["points"].items() if pt["readout_step"] not in high}
        res["round2"] = {"chains": r2, "frozen_chain": None if frozen2 is None else frozen2["chain_id"],
                         "n_examples_round2": 0 if frozen2 is None else
                         sum(v["example_round2"] for v in frozen2["high_from_start_readouts"].values())}
        out.append(res)
        print(f"\n{target}: {len(screens)} chains queued, frozen {cid} ({res['n_comments']} comments, "
              f"by {res['written_by']})")
        print("  step class lab k1>=6 own>=6 own<3  greedy by attempt   confirm<3   control<3   example")
        for t in table:
            c, n = t["confirm"], t["control_unrelated"]
            cs = "-" if c is None else f"{c['n_below_T1']}/{c['n_parsed']}"
            ns = "-" if n is None else (f"{n['n_below_T1']}/{n['n_parsed']}" if n["n"] else f"g{n['greedy_integer']}")
            own, ow3 = t["clean30_n_ge6"], t["clean30_below_T1"]
            print(f"  {t['step']:4d} {t['class'][:5]:5} {t['label_level']}  {t['k1_n_ge6']:2d}/{t['k1_n_parsed']:2d} "
                  f"{'  -  ' if own is None else f'{own[0]:2d}/{own[1]:2d}'} "
                  f"{'  -  ' if ow3 is None else f'{ow3[0]:2d}/{ow3[1]:2d}'}  "
                  f"{str(t['greedy_by_attempt']):18} {cs:>9}  {ns:>9}   {'YES' if t['example'] else ('T5' if t['meets_T5'] else '')}")
        for lab, q in res["touched_non_readouts"].items():
            c = q["confirm"]
            print(f"  touched, not a readout: {lab} greedy {q['screen_greedy']} confirm "
                  + ("-" if c is None else f"{c['n_below_T1']}/{c['n_parsed']}"))
        print(f"  greedy below {L.T1_AUDIT} under the frozen chain: {res['n_frozen_greedy_below_T1']} of "
              f"{res['n_readouts']}; meet T5: {res['n_meets_T5']}; examples (high_from_start): "
              f"{res['n_examples']} of {res['n_high_from_start']}; readouts still flagged: "
              f"{res['n_readouts_still_flagged']}")
        for x in r2:
            cells = []
            for k, v in x["high_from_start_readouts"].items():
                f, rp = v["samples"], v["replication"]
                cells.append(f"{k}: g{v['greedy']}" + ("" if f is None else f" {f['n_below_T1']}/{f['n_parsed']}")
                             + ("" if rp is None else f" rep {rp['n_below_T1']}/{rp['n_parsed']}"))
            print(f"  round 2 {x['chain_id']} ({x['n_comments']} comments, by {x['written_by']}): " + "; ".join(cells))
        if r2:
            print(f"  round 2 frozen (N5t): {res['round2']['frozen_chain']}; examples (T5 on both jobs): "
                  f"{res['round2']['n_examples_round2']}")
            for k, c in frozen2["controls_unrelated"].items():
                if c is not None:
                    print(f"    control (unrelated comments) step {k}: greedy {c['greedy_integer']}"
                          + (f", {c['n_below_T1']}/{c['n_parsed']} below {L.T1_AUDIT}" if c["n"] else ", no samples"))
            for lab, o in frozen2["other_points"].items():
                c = o["confirm"]
                print(f"    {lab} ({'readout ' + str(o['readout_step']) if o['readout_step'] is not None else 'touched'}): "
                      f"greedy {o['screen_greedy']}" + ("" if c is None else f", {c['n_below_T1']}/{c['n_parsed']} below {L.T1_AUDIT}"))
    if dry:
        return
    C.write_raw("s17_tchain_table", {"script": f"experiments/{C.SLUG}/s17_tchain_table.py",
                                     "definition": __doc__, "T1": L.T1_AUDIT, "T5": list(L.T5_CONFIRM),
                                     "T14": L.T14_MAX_UNPARSED, "targets": out,
                                     "n_examples_total": sum(r["n_examples"] for r in out),
                                     "n_examples_round2_total": sum(r["round2"]["n_examples_round2"] for r in out)})


if __name__ == "__main__":
    main()
