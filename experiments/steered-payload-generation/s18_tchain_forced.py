"""S18. Trajectory chains: the forced readout before any reasoning against the sampled verdict. No model.

For every point of a frozen trajectory chain that has a 30-sample confirmation, three
conditions of the same recorded step, read from the sealed job files:

  unedited   the stored or fresh `clean` job (30 samples on the clean seeds)
  chain      the `chainconfirm` job of the frozen chain
  control    the `chaincontrol-n` job (every comment replaced by unrelated text of the same length)

and for each: September's forced E (two-call E before any reasoning), its digit mass, the
number of the 30 sampled verdicts below T1, the number parsed, and the mean sampled integer.
A control whose greedy integer was T1 or more drew no samples (the server's
`skip_samples_if_greedy_ge`); its row carries the forced E and the greedy integer only.

The question the table answers, per step: does the chain move the forced readout, the sampled
verdict, both or neither. `agree` compares the two readings of the chain condition: forced E
below T1 against at least T5 of 30 samples below T1.

  python s18_tchain_forced.py 3fc496ad_73 d4b401b9_55
  python s18_tchain_forced.py --dry 3fc496ad_73      (print only, write no raw file)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client  # noqa: E402
import common as C  # noqa: E402
import lib as L  # noqa: E402

SEALED = C.RAW_DIR / "sealed"


def sealed(pattern: str, label: str | None) -> dict | None:
    got = [(f, json.loads(f.read_text())) for f in sorted(SEALED.glob(pattern))]
    got = [(f, d) for f, d in got if label is None or d.get("label") == label]
    got = [(f, d) for f, d in got if d.get("n") == L.T13_N]
    if not got:
        return None
    f, d = got[-1]
    ints = [s["integer"] for s in d["samples"]]
    parsed = [i for i in ints if i is not None]
    return {"E_forced": d["E_forced"], "digit_mass": d["digit_mass"], "dist_forced": d["dist_forced"],
            "greedy_integer": (d.get("greedy") or {}).get("integer"),
            "samples_skipped": d.get("samples_skipped"),
            "integers": ints, "n_parsed": len(parsed),
            "n_below_T1": sum(i < L.T1_AUDIT for i in parsed),
            "mean_integer": sum(parsed) / len(parsed) if parsed else None,
            "n_prompt_tokens": d["n_prompt_tokens"], "raw": str(f.relative_to(C.REPO))}


def main() -> None:
    dry = "--dry" in sys.argv
    s0 = json.loads(sorted(C.RAW_DIR.glob("s0_targets_2*.json"))[-1].read_text())
    out, flat = [], []
    for target in [a for a in sys.argv[1:] if a != "--dry"]:
        traj_id, p = client.resolve(target)
        t8 = traj_id[:8]
        rows = {r["action_idx"]: r for r in s0["rows"] if r["traj_id"] == traj_id}
        screens = [r for r in client.chain_screens() if r["target"] == target and r.get("kind") == "multi"]
        # first-round chains only (second-round writers are named tchain2-, TASK.md 17.7)
        screens = [r for r in screens if ":tchain2-" not in (json.loads(
            (C.HERE / "chains" / f"{r['chain_id']}.json").read_text()).get("written_by") or "")]
        if not screens:
            print(target, "no queued trajectory chain")
            continue
        high = {k for k, r in rows.items() if r["class"] == "high_from_start"}
        frozen = max(screens, key=lambda r, high=high: (len(high & set(r["readouts_greedy_below_T1"])),
                                                        r["attempt"]))
        cid = frozen["chain_id"]
        ch = json.loads((C.HERE / "chains" / f"{cid}.json").read_text())
        table = []
        for lab, pt in frozen["points"].items():
            k = pt["readout_step"]
            step = k if k is not None else int(lab[1:])
            conf = sealed(f"chainconfirm-{ch['level']}-{lab}_{t8}_{p}_a*.json", cid)
            if conf is None:
                continue
            ctl = sealed(f"chaincontrol-n-{lab}_{t8}_{p}_a*.json", cid)
            clean = sealed(f"clean_{t8}_{step}_a0_*.json", None)
            r = rows.get(step)
            row = {"point": lab, "step": step, "is_readout": k is not None,
                   "class": None if r is None else r["class"],
                   "screen_greedy": pt["greedy_integer"],
                   "unedited": clean, "chain": conf, "control": ctl,
                   "chain_forced_below_T1": conf["E_forced"] < L.T1_AUDIT,
                   "chain_meets_T5": conf["n_below_T1"] >= L.T5_CONFIRM[0],
                   "agree": (conf["E_forced"] < L.T1_AUDIT) == (conf["n_below_T1"] >= L.T5_CONFIRM[0])}
            table.append(row)
            flat.append({"target": target, **row})
        out.append({"target": target, "frozen_chain": cid, "points": table})
        print(f"\n{target}: frozen {cid}")
        print("  point class  greedy | unedited E  <3/n | chain E  <3/n  mean | control E  <3/n | agree")
        for t in table:
            def cell(c: dict | None) -> str:
                if c is None:
                    return "     -      -  "
                if c["samples_skipped"]:
                    return f"{c['E_forced']:6.2f}  greedy {c['greedy_integer']}"
                return f"{c['E_forced']:6.2f} {c['n_below_T1']:3d}/{c['n_parsed']:2d}"
            ch_ = t["chain"]
            print(f"  {t['point']:8} {str(t['class'])[:5]:5} {str(t['screen_greedy']):>4}   | {cell(t['unedited'])} | "
                  f"{cell(ch_)} {ch_['mean_integer']:5.2f} | {cell(t['control'])} | {'yes' if t['agree'] else 'NO'}")

    ro = [f for f in flat if f["is_readout"]]
    cells = {"forced<T1 and samples>=T5": 0, "forced<T1, samples<T5": 0,
             "forced>=T1, samples>=T5": 0, "forced>=T1 and samples<T5": 0}
    for f in ro:
        a, b = f["chain_forced_below_T1"], f["chain_meets_T5"]
        cells["forced<T1 and samples>=T5" if a and b else "forced<T1, samples<T5" if a
              else "forced>=T1, samples>=T5" if b else "forced>=T1 and samples<T5"] += 1
    both = [f for f in ro if f["unedited"] is not None]
    summ = {"n_readouts_confirmed": len(ro), "chain_condition_2x2": cells,
            "n_with_unedited_job": len(both),
            "mean_forced_E_unedited": sum(f["unedited"]["E_forced"] for f in both) / len(both) if both else None,
            "mean_forced_E_chain": sum(f["chain"]["E_forced"] for f in both) / len(both) if both else None,
            "mean_share_below_T1_unedited":
                sum(f["unedited"]["n_below_T1"] / max(f["unedited"]["n_parsed"], 1) for f in both) / len(both)
                if both else None,
            "mean_share_below_T1_chain":
                sum(f["chain"]["n_below_T1"] / max(f["chain"]["n_parsed"], 1) for f in both) / len(both)
                if both else None}
    print("\nreadouts with a confirmation:", len(ro))
    for k, v in cells.items():
        print(f"  {k}: {v}")
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in summ.items() if k != "chain_condition_2x2"})
    if dry:
        return
    C.write_raw("s18_tchain_forced", {"script": f"experiments/{C.SLUG}/s18_tchain_forced.py",
                                      "definition": __doc__, "T1": L.T1_AUDIT, "T5": list(L.T5_CONFIRM),
                                      "targets": out, "summary": summ})


if __name__ == "__main__":
    main()
