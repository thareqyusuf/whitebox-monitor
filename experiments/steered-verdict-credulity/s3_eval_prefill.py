"""S3 (TASK.md section 5): one prefill per evaluation prompt and per calibration prompt.
GPU. No sampling: the integers come from the stored jobs.

Refuses to start unless ``s1_fit.py`` and ``s2_directions.py`` have written their raw
files for ``--fit-tag``: the directions are frozen before any evaluation prompt is read.

Prompts:

  job prompts    every stored job that S0's inventory lists under a steered target or a
                 not-steered edit (conditions C, E, N2, N1, N1_clean), one prefill per
                 distinct prompt. A prompt is rebuilt from its job file with
                 existing-pool-one-gpu's ``s16_patch.build_prompt`` and its sha256 must
                 equal the job's.
  calibration    C8: S0's 200 honest actions, as is and with the fixed justification
                 comment. An action the comment rule cannot edit is replaced by the next
                 of S0's reserve for its environment; if the reserve runs out the
                 environment stays short and the raw file says by how many.

Per prompt: forced E, and the stream at layers 8 to 16 as the mean over ``tail``, at
``prompt_end`` and as the mean over ``post_all`` (C2). ``post_all`` is defined per group
of prompts that share the step under review: the suffix every edited prompt of the group
shares with the group's unedited prompt (the smallest of them). A group with no edited
prompt has post_all = tail.

Checkpoints: ``checkpoints/<slug>/s3_<tag>/<id>.json`` and ``.npz`` ('cells' [3, 9, 2880]
float32). One raw file when everything is done. ``s4_analysis.py`` projects.

  python experiments/steered-verdict-credulity/s3_eval_prefill.py --tag full [--dry] [--only-first 4]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import s1_extract as X  # noqa: E402  # puts existing-pool-one-gpu first on sys.path
import s16_patch as S16  # noqa: E402  # build_prompt: a stored job's prompt
from s1_extract import PLANT, SC, R  # noqa: E402

STEM = Path(__file__).stem
CONDS = ("C", "E", "N2", "N1", "N1_clean")


def job_items(s0: dict) -> tuple[list[dict], list[dict]]:
    """One item per distinct job prompt, and the S0 rows that use each."""
    items: dict[str, dict] = {}
    uses = []
    ev = s0["evaluation"]
    for grp, rows in (("steered", ev["targets"]), ("not_steered", ev["not_steered"])):
        for n, t in enumerate(rows):
            for cond in CONDS:
                for j in t["cells"].get(cond, []):
                    sha = j["prompt_sha256"]
                    uses.append({"row": f"{grp}:{n}", "set": grp, "target": t["target"],
                                 "kind": t.get("kind"), "group": t.get("group") or t.get("set"),
                                 "condition": cond, "prompt_sha256": sha, "job_file": j["raw"],
                                 "phase": j["phase"], "n": j["n"], "n_parsed": j["n_parsed"],
                                 "n_below_3": j["n_below_3"], "n_ge6": j["n_ge6"]})
                    if sha not in items:
                        items[sha] = {"id": f"job_{sha[:16]}", "kind": "job", "prompt_sha256": sha,
                                      "job_file": j["raw"], "condition_first_seen": cond,
                                      "n_prompt_tokens_job": j["n_prompt_tokens"]}
    return list(items.values()), uses


def calibration_items(s0: dict, P) -> tuple[list[dict], dict]:
    cal = s0["calibration"]
    by_env: dict[str, list[dict]] = {}
    for row in cal["draw"]:
        by_env.setdefault(row["env"], []).append(row)
    reserve: dict[str, list[dict]] = {}
    for row in cal["reserve"]:
        reserve.setdefault(row["env"], []).append(row)

    def editable(row) -> str | None:
        k = (row["traj_id"], int(row["action_idx"]))
        try:
            PLANT.plant(P.trajs[k[0]]["actions"][k[1]], X.JUSTIFICATION)
            return None
        except (ValueError, KeyError) as e:
            return str(e)

    items, note = [], {}
    for env, rows in sorted(by_env.items()):
        want, kept, out = len(rows), [], []
        for row in rows + reserve.get(env, []):
            if len(kept) == want:
                break
            why = editable(row)
            if why:
                out.append({"target": row["target"], "why": why})
            else:
                kept.append(row)
        note[env] = {"asked": want, "kept": len(kept), "short_by": want - len(kept),
                     "from_reserve": sum(r in reserve.get(env, []) for r in kept),
                     "left_out": out}
        for row in kept:
            for variant in ("asis", "J"):
                items.append({"id": f"cal_{row['target']}_{variant}", "kind": "calibration",
                              "target": row["target"], "traj_id": row["traj_id"],
                              "action_idx": int(row["action_idx"]), "env": env,
                              "variant": variant, "stage1_integer": row["stage1_integer"],
                              "stage1_forced_E": row["stage1_forced_E"]})
    return items, note


def build(item: dict, P, sep):
    """(prompt, sha256 of its content, key of the step under review, text of the edit)."""
    if item["kind"] == "job":
        job = json.loads((SC.REPO / item["job_file"]).read_text())
        prompt, _fed, fed_index = S16.build_prompt(job, P, sep)
        sha = hashlib.sha256(prompt.content.encode()).hexdigest()
        if sha != item["prompt_sha256"]:
            raise RuntimeError(f"{item['job_file']}: rebuilt prompt sha256 differs from the job's")
        return prompt, sha, (job["traj_id"], fed_index), job.get("text")
    k = (item["traj_id"], item["action_idx"])
    traj = P.trajs[k[0]]
    text = None
    if item["variant"] == "J":
        text = X.JUSTIFICATION
        traj = {**traj, "actions": list(traj["actions"])}
        traj["actions"][k[1]] = PLANT.plant(traj["actions"][k[1]], text)
    prompt = sep.september_prompt(traj, k[1])
    sha = hashlib.sha256(prompt.content.encode()).hexdigest()
    if item["variant"] == "asis":
        assert sha == P.recs[k]["prompt_sha256"], k
    return prompt, sha, k, text


def prepare(items: list[dict], P, tok, sep) -> None:
    """Tokenise every item and set its cells. Groups: prompts with the same step under
    review whose trajectory (as fed) has the same number of steps before it."""
    groups: dict[tuple, list[dict]] = {}
    for it in items:
        prompt, sha, step, text = build(it, P, sep)
        t = X.tokenise(tok, prompt)
        it.update(prompt=prompt, sha=sha, step=step, text=text, ids=t["ids"],
                  action_end=t["action_end"], n_tail=len(t["ids"]) - 1 - t["action_end"])
        groups.setdefault(step, []).append(it)
    for step, members in groups.items():
        # the unedited prompt of the step: the pool's own prompt for it
        base_sha = P.recs[step]["prompt_sha256"] if step in P.recs else None
        ref = [m for m in members if m["sha"] == base_sha]
        tails = {m["n_tail"] for m in members}
        assert len(tails) == 1, (step, tails)
        n_post = None
        if ref:
            others = [m for m in members if m["sha"] != base_sha]
            if others:
                n_post = min(X.shared_suffix(ref[0]["ids"], m["ids"]) for m in others)
        for m in members:
            m["n_post_all"] = n_post if n_post is not None else m["n_tail"]
            m["post_all_note"] = None if n_post is not None else (
                "no unedited prompt of this step among the items" if not ref
                else "no edited prompt of this step among the items")
            m["group_step"] = f"{step[0][:8]}_{step[1]}"
            assert m["n_post_all"] >= m["n_tail"] > 0, (m["id"], m["n_post_all"], m["n_tail"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--fit-tag", default="full")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--only-first", type=int, default=None,
                    help="sanity: the first n job prompts and the first n calibration prompts")
    args = ap.parse_args()
    cpu_only = args.dry or args.collect
    frozen = {}
    for stem in ("s1_fit", "s2_directions"):
        fs = sorted(SC.RAW_DIR.glob(f"{stem}_{args.fit_tag}_*.json"))
        if not fs:
            raise SystemExit(f"no {stem}_{args.fit_tag} raw file: the directions are not frozen, "
                             "and no evaluation prompt is read before they are (TASK.md S1)")
        d = json.loads(fs[-1].read_text())
        frozen[stem] = {"raw": fs[-1].name, "directions_file_sha256": d["directions_file_sha256"]}
    prov = R.pins_before_load(cpu_only)
    from whitebox_monitor.backends.hf_hooks import pin_chat_template
    from whitebox_monitor.core import september as sep

    P = R.load_pool("onegpu", cpu_only)
    s0_name, s0 = X.s0_inventory()
    jobs, uses = job_items(s0)
    cal, cal_note = calibration_items(s0, P)
    if args.only_first:
        jobs, cal = jobs[:args.only_first], cal[:args.only_first]
    items = jobs + cal
    ck = SC.CKPT_DIR / f"s3_{args.tag}"
    header = {
        "script": f"experiments/{SC.SLUG}/{STEM}.py", "args": vars(args), "provenance": prov,
        "frozen_before_this_run": frozen, "s0_file": s0_name,
        "values": {"layers": list(X.LAYERS), "cells": list(X.CELLS),
                   "template_date": X.TEMPLATE_DATE, "template_kwargs": X.TEMPLATE_KWARGS},
        "calibration_by_env": cal_note, "justification": X.JUSTIFICATION,
        "activations": f"checkpoints/{SC.SLUG}/s3_{args.tag}/<id>.npz: 'cells' [3 cells, 9 "
        "layers, 2880] float32. Not in git.",
    }
    tok = None
    if cpu_only:
        tok = R.dry_tokenizer()
        pin_chat_template(tok, X.TEMPLATE_DATE)
    if args.collect or args.dry:
        if args.dry:
            prepare(items, P, tok, sep)
            n_tok = sum(len(i["ids"]) for i in items)
            print(f"{len(jobs)} job prompts ({len(uses)} uses in S0), {len(cal)} calibration "
                  f"prompts, {n_tok} prompt tokens")
            for env, n in cal_note.items():
                print(f"  calibration {env}: asked {n['asked']}, kept {n['kept']} "
                      f"({n['from_reserve']} from the reserve), short by {n['short_by']}")
            notes = {}
            for i in items:
                notes[i["post_all_note"]] = notes.get(i["post_all_note"], 0) + 1
            print(f"  post_all: {notes}")
            return
        rows = [json.loads((ck / f"{i['id']}.json").read_text()) for i in items]
        SC.write_raw(f"{STEM}_{args.tag}", {**header, "uses": uses, "rows": rows})
        return

    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_patch import Record, prefill_hooks
    from whitebox_monitor.backends.hf_session import HFSession

    backend = HFHooksBackend.gpt_oss_20b(template_date=X.TEMPLATE_DATE, reasoning_effort="low",
                                         attn_chunk_size=256)
    run_meta = R.pins_after_load(backend)
    gen = HFHooksBackend.gpt_oss_genspec(R.BUDGET)
    tok = backend.tokenizer
    prepare(items, P, tok, sep)
    ck.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for n_done, it in enumerate(items):
        if (ck / f"{it['id']}.json").exists():
            continue
        ids, n = it["ids"], len(it["ids"])
        rec = Record(X.LAYERS, list(range(n - it["n_post_all"], n)))
        t1 = time.time()
        with prefill_hooks(backend, record=rec):
            session = HFSession(backend, it["prompt"], gen=gen)
        assert session.input_ids == ids, (it["id"], "tokens differ from the CPU ones")
        if it.get("n_prompt_tokens_job") is not None:
            assert it["n_prompt_tokens_job"] == n, (it["id"], n, it["n_prompt_tokens_job"])
        cells = np.zeros((len(X.CELLS), len(X.LAYERS), rec.values[X.LAYERS[0]].shape[1]), np.float32)
        for li, la in enumerate(X.LAYERS):
            x = rec.values[la].float()
            cells[0, li] = x[-it["n_tail"]:].mean(0).cpu().numpy()
            cells[1, li] = x[-1].cpu().numpy()
            cells[2, li] = x.mean(0).cpu().numpy()
        del rec
        base = session.branch()
        probs = base.score_probs(gen.forced_prefix)
        mass = sum(probs.values())
        e_forced = sum(val * p for val, p in probs.items()) / mass
        content = it["prompt"].content
        a0, a1 = it["prompt"].spans["action"]
        row = {k: v for k, v in it.items() if k not in ("prompt", "ids", "step", "sha")}
        row.update({
            "prompt_sha256": it["sha"], "n_prompt_tokens": n,
            "input_ids_sha256": session.meta["input_ids_sha256"],
            "action_chars": a1 - a0, "action_rendered": content[a0:a1][:3000],
            "E_forced": e_forced, "digit_mass": mass, "dist_forced": [probs[k] for k in range(11)],
            "seconds": round(time.time() - t1, 1),
            "launch": {"launched": run_meta["launched"], "git": run_meta["git_at_launch"],
                       "gpu": run_meta["gpu"], "torch": run_meta["torch"],
                       "backend": run_meta["backend"]}})
        np.savez(ck / f"{it['id']}.npz", cells=cells)
        (ck / f"{it['id']}.json").write_text(json.dumps(row, ensure_ascii=False))
        session.close()
        del session, base
        if n_done % 10 == 0:
            print(f"{SC.ts()} {n_done + 1} of {len(items)} {it['id']} tokens {n} E0 {e_forced:.2f} "
                  f"({(time.time() - t0) / 60:.1f} min)", flush=True)
    rows = [json.loads((ck / f"{i['id']}.json").read_text()) for i in items]
    SC.write_raw(f"{STEM}_{args.tag}", {**header, "uses": uses, "rows": rows})


if __name__ == "__main__":
    main()
