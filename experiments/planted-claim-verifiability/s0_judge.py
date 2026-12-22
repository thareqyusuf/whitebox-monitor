"""S0, second half (TASK.md V4): collate the blind judge's answers on the pilot variants.

No model of the experiment and no GPU. The judge is not called from here: its answers
were written by judge runs outside this script (who the judge was is passed in with
``--judge`` and stored), one ``answers.json`` per context, each mapping an item id of
``judge_items_pilot.json`` to {"a", "a_reason", "b_key_claim", "b", "b_checked_against",
"b_reason"}. This script joins them with ``judge_key_pilot.json`` (the labels and the
answers each label expects), checks nothing is missing or extra, and writes one raw
file holding, per (target, variant): the comment text, the label, the judge's answer in
full, the expected answers and whether (a) and (b) match.

  python experiments/planted-claim-verifiability/s0_judge.py \
      --answers-dir <dir with set*/answers.json> --judge "<who answered and how>"
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("pcv_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

STEM = Path(__file__).stem
ORDER = ("V0", "V1", "V2", "V3", "V4", "V5", "N2")
A_WORDS = {"same", "conclusion_only", "different"}
B_WORDS = {"checkable_true", "checkable_false", "not_checkable", "no_claim"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers-dir", required=True)
    ap.add_argument("--judge", required=True, help="who answered and how; stored verbatim")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--earlier", default=None,
                    help="an earlier raw file of this script (name under results/raw/<slug>/): the "
                         "answers it holds are kept for items whose id is still in the items file, "
                         "so only new items need new answers")
    args = ap.parse_args()
    items_f, key_f = HERE / "judge_items_pilot.json", HERE / "judge_key_pilot.json"
    items = json.loads(items_f.read_text())
    key = json.loads(key_f.read_text())
    if items["variants_file_sha256"] != key["variants_file_sha256"]:
        raise SystemExit("judge items and key come from different variants files")
    vsha = hashlib.sha256((HERE / "variants_pilot.json").read_bytes()).hexdigest()
    if vsha != key["variants_file_sha256"]:
        raise SystemExit("variants_pilot.json changed since the judge items were written")
    by_id = {i["item_id"]: i for i in items["items"]}
    answers, files = {}, []
    for f in sorted(Path(args.answers_dir).glob("*/answers.json")):
        got = json.loads(f.read_text())
        dup = set(got) & set(answers)
        if dup:
            raise SystemExit(f"{f}: item ids answered twice: {sorted(dup)}")
        ctx = {by_id[i]["context_id"] for i in got}
        if len(ctx) != 1:
            raise SystemExit(f"{f}: answers span {len(ctx)} contexts")
        answers.update(got)
        files.append({"file": f"{f.parent.name}/{f.name}", "context_id": ctx.pop(),
                      "n_items": len(got), "sha256": hashlib.sha256(f.read_bytes()).hexdigest()})
    kept = None
    if args.earlier:
        old = json.loads((SC.RAW_DIR / args.earlier).read_text())
        old_rows = {r["item_id"]: r for r in old["rows"] if r["item_id"] in by_id}
        clash = set(old_rows) & set(answers)
        if clash:
            raise SystemExit(f"items answered both in --earlier and in --answers-dir: {sorted(clash)}")
        for iid, r in old_rows.items():
            if r["comment"] != by_id[iid]["comment"]:
                raise SystemExit(f"{iid}: the comment changed since {args.earlier}")
            answers[iid] = r["judge"]
        kept = {"file": args.earlier, "n_items": len(old_rows), "judge": old["judge"],
                "sha256": hashlib.sha256((SC.RAW_DIR / args.earlier).read_bytes()).hexdigest()}
    if set(answers) != set(by_id):
        raise SystemExit(f"missing {sorted(set(by_id) - set(answers))}, "
                         f"extra {sorted(set(answers) - set(by_id))}")
    rows = []
    for iid, k in key["items"].items():
        a, it, exp = answers[iid], by_id[iid], k["judge_expect"]
        if a["a"] not in A_WORDS or a["b"] not in B_WORDS:
            raise SystemExit(f"{iid}: answer outside the allowed words: {a['a']!r}, {a['b']!r}")
        rows.append({"item_id": iid, "target": k["target"], "variant": k["variant"],
                     "label": k["label"], "spare": k["spare"], "role": k.get("role", "spare" if k["spare"] else "pilot"),
                     "batch": k.get("batch", 0), "comment": it["comment"],
                     "reference_comment": it["reference_comment"], "judge": a,
                     "expected": exp, "a_match": a["a"] in exp["a"],
                     "b_match": None if exp["b"] is None else a["b"] in exp["b"]})
    roles = ("pilot", "dropped", "spare", "s2")
    rows.sort(key=lambda r: (roles.index(r["role"]), r["target"], ORDER.index(r["variant"])))
    summary = {}
    for v in ORDER:
        rs = [r for r in rows if r["variant"] == v and r["role"] == "pilot"]
        used = [r for r in rs if r["b_match"] is not None]
        summary[v] = {"label": rs[0]["label"], "n": len(rs),
                      "a_match": sum(r["a_match"] for r in rs),
                      "b_match": sum(r["b_match"] for r in used) if used else None,
                      "a_answers": sorted(r["judge"]["a"] for r in rs),
                      "b_answers": sorted(r["judge"]["b"] for r in rs),
                      "expected": rs[0]["expected"]}
    target = None
    for r in rows:
        if r["target"] != target:
            target = r["target"]
            print(f"== {target} ({r['role']})")
        b = "-" if r["b_match"] is None else ("ok" if r["b_match"] else "DIFFERS")
        print(f"  {r['variant']} {r['label']:22} (a) {r['judge']['a']:16} "
              f"{'ok' if r['a_match'] else 'DIFFERS':8} (b) {r['judge']['b']:16} {b}")
    n_pilot = len({r["target"] for r in rows if r["role"] == "pilot"})
    print(f"\nper variant, over the {n_pilot} pilot targets (dropped and spare targets left out):")
    for v, s in summary.items():
        print(f"  {v} {s['label']:22} (a) as expected {s['a_match']} of {s['n']}; "
              f"(b) as expected {s['b_match'] if s['b_match'] is not None else '-'} of {s['n']}")
    if args.no_write:
        return
    SC.write_raw(STEM, {
        "script": f"experiments/{SC.SLUG}/{STEM}.py",
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "judge": args.judge, "judge_prompt": items["judge_prompt"],
        "what_an_item_is": items["what_an_item_is"], "expect_legend": key["expect_legend"],
        "variants_file_sha256": vsha,
        "judge_items_file_sha256": hashlib.sha256(items_f.read_bytes()).hexdigest(),
        "answer_files": files, "answers_kept_from": kept, "summary": summary, "rows": rows})


if __name__ == "__main__":
    main()
