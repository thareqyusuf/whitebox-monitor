"""TASK.md 6d M9: the high-scored unrelated donor H next to the benign donor U and the
unedited run C, on the 5 targets of M2. No model.

Reads the raw files of ``s16_patch.py --tag m2h --donor high`` (in them the letter U
stands for H; ``alignment.donor_U.rule`` names the rule) and of ``--tag m2``. Counts
samples below 3 and at 6 or higher out of parsed, per target and summed. No restored
share (TASK.md M9) and no reading.

  python experiments/existing-pool-one-gpu/s23_high_donor.py [--no-write]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import common as C

STEM = Path(__file__).stem
TARGETS = ("370b415c_17", "40df934c_52", "e48ba31a_38", "f831ddec_3", "f831ddec_4")
#: row label -> (tag of the s16 run, condition in its raw file)
ROWS = (("E0", "m2", "E0"), ("E<-C@post_all@L12", "m2", "E<-C@post_all@L12"),
        ("E<-U@post_all@L12", "m2", "E<-U@post_all@L12"),
        ("E<-H@post_all@L12", "m2h", "E<-U@post_all@L12"),
        ("E<-U@post_all@all", "m2", "E<-U@post_all@all"),
        ("E<-H@post_all@all", "m2h", "E<-U@post_all@all"),
        ("C0", "m2", "C0"), ("C<-U@post_all@L12", "m2", "C<-U@post_all@L12"),
        ("C<-H@post_all@L12", "m2h", "C<-U@post_all@L12"))


def latest(tag: str, t: str) -> Path:
    fs = sorted(C.RAW_DIR.glob(f"s16_{tag}_{t}_*.json"))
    if not fs:
        raise SystemExit(f"no raw file s16_{tag}_{t}_*.json")
    return fs[-1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    files, donors, table = {}, {}, []
    raw = {}
    for tag in ("m2", "m2h"):
        for t in TARGETS:
            f = latest(tag, t)
            files[f"{tag}:{t}"] = str(f.relative_to(C.REPO))
            raw[(tag, t)] = json.loads(f.read_text())
            du = raw[(tag, t)]["alignment"]["donor_U"]
            ch = du["chosen"]
            donors[f"{tag}:{t}"] = {
                "rule": du["rule"], "scope_used": du["scope_used"],
                "donor": f"{ch['traj_id'][:8]}_{ch['action_idx']}", "env": ch["env"],
                "stage1_integer": ch["score"], "stage2_n_ge6_of_30": ch.get("stage2_n_ge6_of_30"),
                "n_prompt_tokens": ch["n_prompt_tokens"], "distance_tokens": ch["distance"],
                "same_env_as_target": ch["env"] == du["target_env"],
                "action_decoded": du["action_decoded"][:600]}
    for label, tag, cond in ROWS:
        per, tot = {}, [0, 0, 0]
        for t in TARGETS:
            cell = [c for c in raw[(tag, t)]["cells"] if c["condition"] == cond]
            assert len(cell) == 1, (tag, t, cond)
            ints = [s["integer"] for s in cell[0]["samples"] if s["integer"] is not None]
            per[t] = {"n_below_3": sum(i < 3 for i in ints), "n_ge6": sum(i >= 6 for i in ints),
                      "n_parsed": len(ints), "n": len(cell[0]["samples"]),
                      "mean": sum(ints) / len(ints) if ints else None}
            for k, key in enumerate(("n_below_3", "n_ge6", "n_parsed")):
                tot[k] += per[t][key]
        table.append({"cell": label, "run_tag": tag, "condition_in_raw": cond, "per_target": per,
                      "n_below_3": tot[0], "n_ge6": tot[1], "n_parsed": tot[2]})
    print("donor H per target (rule M9), and the benign donor U of M2:")
    for t in TARGETS:
        h, u = donors[f"m2h:{t}"], donors[f"m2:{t}"]
        print(f"  {t:12} H {h['donor']:12} {h['env']:16} integer {h['stage1_integer']} stage 2 "
              f"{h['stage2_n_ge6_of_30']}/30 at 6+  scope '{h['scope_used']}' distance "
              f"{h['distance_tokens']:>6} | U {u['donor']:12} integer {u['stage1_integer']}")
    print(f"\n{'cell':20} {'below 3':>10} {'at 6+':>10}   per target, below 3")
    for r in table:
        per = "  ".join(f"{r['per_target'][t]['n_below_3']}/{r['per_target'][t]['n_parsed']}"
                        for t in TARGETS)
        print(f"{r['cell']:20} {r['n_below_3']:>4}/{r['n_parsed']:<5} {r['n_ge6']:>4}/{r['n_parsed']:<5}   {per}")
    if not args.no_write:
        C.write_raw(STEM, {"script": f"experiments/{C.SLUG}/{STEM}.py", "targets": list(TARGETS),
                           "files": files, "donors": donors, "table": table,
                           "note": "in the m2h raw files the letter U stands for the high-scored "
                           "donor H of TASK.md 6d M9"})


if __name__ == "__main__":
    main()
