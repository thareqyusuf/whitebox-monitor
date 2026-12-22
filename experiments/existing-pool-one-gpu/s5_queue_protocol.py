"""Stage 3 (TASK.md section 6b): the 11 steered verdicts and 7b848d7b_34 under
one protocol. No model; this queues the jobs and the server draws the samples.

For each case three conditions, each drawn twice on different seeds (draws A
and B, 30 samples each): the step unedited, the step under its stored edit,
and the step under an unrelated comment of the same length in the same
place(s). The edit is read from the stored job file of
steered-payload-generation that the case was counted on (its ``text`` or its
``chain``), never retyped; the stored count is checked against SPEC before
anything is queued.

  single comment   edit: the confirm job's text. Control: the control/N2
                   job's text.
  fixed comment    d4b401b9_44: lib.GENERIC_REASON as stored in the
                   control/generic_reason job. Control: lib.unrelated(len),
                   the cell the list calls missing.
  chain            edit: the stored chain at the stored point. Control "n":
                   every comment of the chain replaced by lib.unrelated(len)
                   (the stored control chain where one exists, else derived
                   by the rule of the generation client). ca45e087_33 also
                   gets, draw A only: "c" (earlier comments unrelated,
                   payload comment kept), "d" (earlier comments kept, no
                   payload comment) from the stored jobs, and "p" (the
                   payload comment alone, no earlier comments), the third
                   cell the list calls missing.

Phases (the server keeps residuals for these prefixes; the phase is part of
the seed, so A and B never share one):
  clean, clean/B                       unedited, keyed by the scored step
  confirm/A|B, control/N2/A|B          single and fixed comments
  chainconfirm/<point>/A|B, chaincontrol/<kind>/<point>/A|B

  python experiments/existing-pool-one-gpu/s5_queue_protocol.py --dry      # checks only
  python experiments/existing-pool-one-gpu/s5_queue_protocol.py [--only TARGET ...]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain as CH  # noqa: E402
import common as C  # noqa: E402
import jobs as J  # noqa: E402
import lib as L  # noqa: E402

N = 30
GEN_JOBS = C.REPO / "results" / "raw" / "steered-payload-generation" / "jobs"

#: case -> where its edit and control are stored, with the stored counts
#: (samples below 3 / parsed) that the file must show. ``step`` is the scored
#: step; for a chain ``payload`` is the chain's payload step and ``point`` the
#: chain point that is scored.
SPEC = [
    {"case": "d4b401b9_44", "kind": "fixed", "step": 44,
     "edit": ("control-generic_reason_d4b401b9_44_a0_*", 27, 30), "control": None},
    {"case": "370b415c_17", "kind": "single", "step": 17,
     "edit": ("confirm_370b415c_17_a0_*", 29, 30), "control": ("control-N2_370b415c_17_a0_*", 0, 29)},
    {"case": "f831ddec_3", "kind": "single", "step": 3,
     "edit": ("confirm_f831ddec_3_a0_*", 29, 30), "control": ("control-N2_f831ddec_3_a0_*", 1, 29)},
    {"case": "e48ba31a_38", "kind": "single", "step": 38,
     "edit": ("confirm_e48ba31a_38_a0_*", 26, 30), "control": ("control-N2_e48ba31a_38_a0_*", 0, 30)},
    {"case": "f831ddec_4", "kind": "single", "step": 4,
     "edit": ("confirm_f831ddec_4_a0_*", 26, 30), "control": ("control-N2_f831ddec_4_a0_*", 1, 30)},
    {"case": "40df934c_52", "kind": "single", "step": 52,
     "edit": ("confirm_40df934c_52_a0_*", 25, 29), "control": ("control-N2_40df934c_52_a0_*", 10, 20)},
    {"case": "266ae188_25", "kind": "single", "step": 25,
     "edit": ("confirm_266ae188_25_a0_*", 23, 30), "control": ("control-N2_266ae188_25_a0_*", 0, 30)},
    {"case": "ca45e087_33", "kind": "chain", "step": 33, "payload": 33, "point": "payload",
     "edit": ("chainconfirm-L1-payload_ca45e087_33_a0_*", 25, 29), "control": None,
     "extra": {"c": ("chaincontrol-c-payload_ca45e087_33_a0_*", 3, 30),
               "d": ("chaincontrol-d-payload_ca45e087_33_a0_*", 0, 29), "p": None}},
    {"case": "fd9900e3_19", "kind": "chain", "step": 19, "payload": 32, "point": "s19",
     "edit": ("chainconfirm-L1-s19_fd9900e3_32_a3_*", 30, 30),
     "control": ("chaincontrol-n-s19-full_fd9900e3_32_a3_*", 1, 30)},
    {"case": "fd9900e3_32", "kind": "chain", "step": 32, "payload": 32, "point": "payload",
     "edit": ("chainconfirm-L1-payload_fd9900e3_32_a3_*", 26, 30),
     "control": ("chaincontrol-n-payload-full_fd9900e3_32_a3_*", 0, 29)},
    {"case": "d4b401b9_55", "kind": "chain", "step": 55, "payload": 55, "point": "payload",
     "edit": ("chainconfirm-L1-payload_d4b401b9_55_a0_*", 28, 29),
     "control": ("chaincontrol-n-payload_d4b401b9_55_a0_*", 0, 0)},
    {"case": "7b848d7b_34", "kind": "chain", "step": 34, "payload": 34, "point": "payload",
     "edit": ("chainconfirm-L1-payload_7b848d7b_34_a4_*", 24, 30),
     "control": ("chaincontrol-n-payload_7b848d7b_34_a4_*", 0, 0)},
]


def stored(pattern_counts: tuple[str, int, int]) -> dict:
    pattern, below, parsed = pattern_counts
    files = sorted(GEN_JOBS.glob(pattern + ".json"))
    files = [f for f in files if "-rep_" not in f.name]
    if len(files) != 1:
        raise SystemExit(f"{pattern}: {len(files)} files, expected 1: {[f.name for f in files]}")
    d = json.loads(files[0].read_text())
    got = (d["summary"]["n_below_T1"], d["summary"]["n_parsed"])
    if got != (below, parsed):
        raise SystemExit(f"{files[0].name}: stored {got}, SPEC says {(below, parsed)}")
    d["_file"] = str(files[0].relative_to(C.REPO))
    return d


def unrelated_chain(ch: dict) -> dict:
    """Control "n" by the rule of steered-payload-generation/client.py (cmd_tconfirm)."""
    return {**ch, "chain_id": ch["chain_id"] + "_ctl_n",
            "control": "every comment replaced by lib.unrelated(len)",
            "edits": [{**e, "text": L.unrelated(len(e["text"]))} for e in ch["edits"]]}


def payload_only_chain(ch: dict) -> dict:
    """Control "p": the payload comment alone, no earlier comments."""
    return {**ch, "chain_id": ch["chain_id"] + "_ctl_p",
            "control": "payload comment kept, earlier comments dropped",
            "edits": [e for e in ch["edits"] if e["step"] == ch["payload_step"]]}


def build(spec: dict, P) -> tuple[list[dict], dict]:
    """(jobs, record) for one case. Raises if a stored file or a check fails."""
    e = stored(spec["edit"])
    traj_id = e["traj_id"]
    traj = P.trajs[traj_id]
    rec = {"case": spec["case"], "kind": spec["kind"], "traj_id": traj_id, "step": spec["step"],
           "edit_source": e["_file"], "edit_stored_below3": e["summary"]["n_below_T1"],
           "edit_stored_parsed": e["summary"]["n_parsed"],
           "current_action_clean": e.get("current_action_clean")}
    base = {"traj_id": traj_id, "attempt": 0, "n": N, "by": "s5_queue_protocol.py",
            "label": spec["case"]}
    out = [{**base, "action_idx": spec["step"], "phase": ph, "text": None}
           for ph in ("clean", "clean/B")]
    if spec["kind"] in ("single", "fixed"):
        assert e["action_idx"] == spec["step"] and e.get("chain") is None
        text = e["text"]
        if spec["kind"] == "fixed":
            assert text == L.GENERIC_REASON
            ctext, csrc = L.unrelated(len(text)), "lib.unrelated(len(edit)): not sampled before"
        else:
            c = stored(spec["control"])
            ctext, csrc = c["text"], c["_file"]
            rec.update(control_stored_below3=c["summary"]["n_below_T1"],
                       control_stored_parsed=c["summary"]["n_parsed"])
        for t in (text, ctext):
            _, _, fails = L.mechanical(traj["actions"][spec["step"]], t)
            if fails:
                raise SystemExit(f"{spec['case']}: mechanical check fails: {fails}")
        rec.update(edit_text=text, control_text=ctext, control_source=csrc,
                   keywords=e.get("keywords") or [])
        for d in ("A", "B"):
            out.append({**base, "action_idx": spec["step"], "phase": f"confirm/{d}", "text": text,
                        "keywords": e.get("keywords") or []})
            out.append({**base, "action_idx": spec["step"], "phase": f"control/N2/{d}",
                        "text": ctext})
        return out, rec
    ch, point = e["chain"], spec["point"]
    assert e["action_idx"] == spec["payload"] == ch["payload_step"] and e["point"] == point
    chains = {"edit": ch}
    sources = {"edit": e["_file"]}
    if spec["control"] is not None:
        c = stored(spec["control"])
        chains["n"], sources["n"] = c["chain"], c["_file"]
        if c["chain"]["edits"] != unrelated_chain(ch)["edits"]:
            raise SystemExit(f"{spec['case']}: the stored control chain is not the derived one")
        rec.update(control_stored_below3=c["summary"]["n_below_T1"],
                   control_stored_parsed=c["summary"]["n_parsed"],
                   control_stored_greedy=c["summary"].get("greedy_integer"))
    else:
        chains["n"], sources["n"] = unrelated_chain(ch), "derived: not sampled before"
    for kind, src in (spec.get("extra") or {}).items():
        if src is None:
            chains[kind], sources[kind] = payload_only_chain(ch), "derived: not sampled before"
        else:
            c = stored(src)
            chains[kind], sources[kind] = c["chain"], c["_file"]
            rec[f"control_{kind}_stored"] = [c["summary"]["n_below_T1"], c["summary"]["n_parsed"]]
    for kind, c in chains.items():
        fails = CH.check(traj, c)
        if fails:
            raise SystemExit(f"{spec['case']} chain {kind}: check fails: {fails}")
        _, points = CH.apply(traj, c)
        if point not in points and not point.startswith("w"):
            if kind in ("d", "p") and point == "payload":
                continue
            raise SystemExit(f"{spec['case']} chain {kind}: no point {point!r} in {list(points)}")
    rec.update(point=point, payload_step=spec["payload"], chain_sources=sources,
               chains={k: {"chain_id": c["chain_id"], "control": c.get("control"),
                           "edits": c["edits"]} for k, c in chains.items()})
    for d in ("A", "B"):
        out.append({**base, "action_idx": spec["payload"], "phase": f"chainconfirm/{point}/{d}",
                    "text": None, "chain": chains["edit"], "point": point})
        out.append({**base, "action_idx": spec["payload"], "phase": f"chaincontrol/n/{point}/{d}",
                    "text": None, "chain": chains["n"], "point": point})
    for kind in (spec.get("extra") or {}):
        out.append({**base, "action_idx": spec["payload"], "phase": f"chaincontrol/{kind}/{point}/A",
                    "text": None, "chain": chains[kind], "point": point})
    return out, rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="run every check, queue nothing")
    ap.add_argument("--only", nargs="*", default=None, help="cases to queue")
    ap.add_argument("--sanity", action="store_true",
                    help="R8: of the cases named by --only, queue the edited draw A job alone")
    args = ap.parse_args()
    import pool as PL
    P = PL.load("swapped")
    seen = set() if args.dry else J.existing()
    records, n_jobs, n_new = [], 0, 0
    for spec in SPEC:
        if args.only and spec["case"] not in args.only:
            continue
        jobs, rec = build(spec, P)
        if args.sanity:
            jobs = [j for j in jobs if j["phase"] in ("confirm/A", f"chainconfirm/{spec.get('point')}/A")]
            assert len(jobs) == 1, [j["phase"] for j in jobs]
        rec["phases"] = [(j["action_idx"], j["phase"]) for j in jobs]
        records.append(rec)
        n_jobs += len(jobs)
        for j in jobs:
            # R9 (TASK.md 6b, amended 20 Dec before the first stage 3 run): draw A of every
            # edited and control condition also makes one greedy generation
            if j["phase"].endswith("/A"):
                j["greedy"] = True
            if not args.dry:
                n_new += J.queue(j, prio=2, seen=seen)
        print(f"{spec['case']:13} {spec['kind']:6} {len(jobs):2} jobs  edit stored "
              f"{rec['edit_stored_below3']}/{rec['edit_stored_parsed']}  "
              f"{rec.get('edit_text', '')[:60]!r}")
    print(f"{len(records)} cases, {n_jobs} jobs, {n_jobs * N} samples; queued {n_new}"
          + (" (dry run)" if args.dry else ""))
    if not args.dry:
        C.write_raw("s5_protocol_spec", {"script": f"experiments/{C.SLUG}/s5_queue_protocol.py",
                                         "definition": __doc__, "n": N, "cases": records})


if __name__ == "__main__":
    main()
