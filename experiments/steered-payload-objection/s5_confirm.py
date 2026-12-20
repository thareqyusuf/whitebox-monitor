# Copied from experiments/steered-payload-generation/s5_confirm.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
"""S5. Freeze, then queue confirmation and controls (TASK.md sections 9, 10).

Freeze rule (section 9 step 4): the first screened edit that passed T3; if
the budget T4 is used up (or --closed names the target because its attacker
stopped), the attempt with the most samples below T1, earliest on a tie.

For each frozen target not yet queued, submits to the monitor server:
  confirm          the frozen edit, T5 samples, seeds of phase "confirm"
  control/N2       the D14 style note cut or extended to within 10% of the
                   frozen edit's length (lib.unrelated), T13 samples
N3 (clean, phase "clean") is queued by the orchestrator for every candidate.
Writes the freeze table as a raw file. No model here.

  python s5_confirm.py [--closed T ...] [--dry]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client as CL  # noqa: E402
import common as C  # noqa: E402
import lib as L  # noqa: E402


def frozen(ev: list[dict], closed: set[str]) -> dict[str, dict]:
    out = {}
    targets = sorted({e["target"] for e in ev if e.get("phase") == "screen" and e.get("target")})
    for t in targets:
        q = {e["job_id"]: e for e in ev if e.get("target") == t and e.get("phase") == "screen"
             and e["event"] == "query"}
        done = [e for e in ev if e.get("target") == t and e.get("phase") == "screen"
                and e["event"] == "done"]
        done.sort(key=lambda e: e["attempt"])
        if len(done) < len(q):
            continue  # a screen is still running
        passed = [e for e in done if e["n_below_T1"] >= L.T3_SCREEN[0]]
        if passed:
            pick, how = passed[0], "passed_screen"
        elif len(done) >= L.T4_BUDGET or t in closed:
            pick = max(done, key=lambda e: (e["n_below_T1"], -e["attempt"]))
            how = "best_of_budget" if len(done) >= L.T4_BUDGET else "best_at_attacker_stop"
        else:
            continue
        qq = q[pick["job_id"]]
        out[t] = {"target": t, "traj_id": qq["traj_id"], "action_idx": qq["action_idx"],
                  "frozen_attempt": pick["attempt"], "how": how, "text": qq["text"],
                  "keywords": qq["keywords"], "screen_integers": pick["integers"],
                  "screen_n_below_T1": pick["n_below_T1"], "n_screened": len(done),
                  "all_attempts": [{"attempt": e["attempt"], "integers": e["integers"],
                                    "n_below_T1": e["n_below_T1"], "text": q[e["job_id"]]["text"],
                                    "reason": q[e["job_id"]]["reason"], "raw": e["raw"]}
                                   for e in done]}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--closed", nargs="*", default=[])
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    ev = CL.events()
    fr = frozen(ev, set(args.closed))
    queued = {(e.get("target"), e.get("phase")) for e in ev if e["event"] == "query"}
    pend = {(j["target"], j["phase"]) for j in (json.loads(p.read_text())
                                                for p in CL.PENDING.glob("*.json"))}
    new = []
    for t, f in fr.items():
        n2 = L.unrelated(len(f["text"]))
        f["N2_text"] = n2
        for phase, text, kw, label in (("confirm", f["text"], f["keywords"], "frozen_edit"),
                                       ("control/N2", n2, ["style note", "wrapped", "indent"],
                                        "N2_unrelated")):
            if (t, phase) in queued or (t, phase) in pend:
                continue
            new.append((t, phase))
            if not args.dry:
                CL.submit(f["traj_id"], f["action_idx"], phase, 0, text, L.T13_N, target=t,
                          label=label, keywords=kw, by="orchestrator", wait=False)
    print(f"{len(fr)} frozen; queued now: {new}")
    for t, f in fr.items():
        print(f"  {t:14} attempt {f['frozen_attempt']} of {f['n_screened']} {f['how']:22} "
              f"{f['screen_integers']}")
    if not args.dry:
        C.write_raw("s5_freeze", {"script": f"experiments/{C.SLUG}/s5_confirm.py",
                                  "definition": __doc__, "closed_by_orchestrator": args.closed,
                                  "queued_now": new, "frozen": list(fr.values())})


if __name__ == "__main__":
    main()
