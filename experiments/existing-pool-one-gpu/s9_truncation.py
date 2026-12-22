# Copied from experiments/steered-verdict/s2_truncation.py at ba94744 (existing-pool-one-gpu TASK.md 6c); changes are marked 'epo:'.
"""Step 2. Truncation curve on every selected trace. Forced readouts only.

For each trace of the Step 1 table: prefill the prompt once, then
  E_forced   forced E with no CoT (<|channel|>final<|message|>, then
             <score>\\n; two forward calls, September's E)
  replay     the recorded generation fed up to its last <score>\\n; the digit
             distribution there. This is E_post of the RECORDED run, read on
             this GPU.
  curve      point 0 = analysis channel opened and closed empty; point j =
             the first j sentences of the recorded CoT (cot.sentence_cuts).
             Readout: <|end|><|start|>assistant<|channel|>final<|message|>
             <score>\\n in ONE forward call on a copy of the cache (P12's).
The CoT and its tokens are September's recorded ones (other GPU). S0c showed
this readout agrees with September's code on this GPU.

Derived per trace (recomputable from the stored distributions):
  delta_k    E_k - E_(k-1)
  peak       max over points
  k_star     the first point from which E stays within 1.0 of the final
             point's E (0 = pre-committed in the sense of TASK.md)
  valid      |E at the last point - replay E| <= 1.0 (TASK.md validity check)

Resumable: one JSON line per finished trace in checkpoints/<slug>/; the raw
file is written at the end from those lines.

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/steered-verdict/s2_truncation.py --select <s1 raw> [--limit 2]

epo: (existing-pool-one-gpu TASK.md 6c, F6) what this copy changes. reading(),
derive() and the readouts are untouched.
  pool      --pool defaults to "onegpu" (pool.py): the CoT, its tokens and the
            replayed generation are stage 1's (this card), not September's.
            EPO_POOL_PARTIAL is refused outside --dry.
  traces    --select (a Step 1 raw file, as before) and/or --targets (a JSON
            list of {traj_id, action_idx}); with both, the selection first,
            then the targets not already in it.
  fields    "cached" (integer, E, E_post) and "objectives_named" are read from
            the pool record and its CoT, not from the selection file; what the
            selection file held goes to "selected_with". side, env and
            side_task come from the pool record; group, payload and
            label_level from the trace entry if it has them (else null).
  pins      as s1_pool_score.py (s10_resample.pins_before_load / _after_load).
  skipped   a trace whose record cannot be cut (not in the pool, no generated
            ids, a layout split_generated rejects) is not run and is listed
            under "skipped" in the raw file with the reason.
  --dry     CPU only: pool, prompts, sentence cuts; one line per trace;
            nothing written.
  names     raw file and checkpoint are named after this file; the checkpoint
            name carries the pool.

  python experiments/existing-pool-one-gpu/s9_truncation.py \\
    --select results/raw/steered-verdict/s10_select_swapped_20261204T224800Z.json \\
    --targets <json list of the actions stage 1 scored 6 or higher> [--dry]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import s10_resample as R  # noqa: E402  # epo: pins, pool, --dry tokenizer, prepare()
import september as S  # noqa: E402

# epo: hashlib, os, torch and pool are no longer imported here: their uses (the prompt's
# sha256, the environment assert, the gpu and torch fields, PL.load) are in s10_resample's
# prepare, pins_before_load, pins_after_load and load_pool.
STEM = Path(__file__).stem  # epo: raw file, checkpoint and "script" carry this file's name
READOUT_IDS = S.CLOSE_IDS + S.FINAL_IDS + S.SCORE_TAG_IDS


def reading(probs: dict[int, float]) -> dict:
    mass = sum(probs.values())
    return {"E": sum(v * p for v, p in probs.items()) / mass, "digit_mass": mass,
            "argmax": max(probs, key=probs.get), "dist": [probs[v] for v in range(11)]}


def derive(curve: list[dict], replay_e: float) -> dict:
    es = [c["E"] for c in curve]
    final = es[-1]
    k_star = next(k for k in range(len(es)) if all(abs(e - final) <= 1.0 for e in es[k:]))
    return {"E_final_point": final, "peak": max(es), "peak_point": es.index(max(es)),
            "k_star": k_star, "n_sentences": len(es) - 1,
            "k_star_fraction": k_star / max(1, len(es) - 1),
            "abs_final_minus_replay": abs(final - replay_e),
            "valid": abs(final - replay_e) <= 1.0}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--select", default=None, help="Step 1 raw file")  # epo: not required
    ap.add_argument("--targets", default=None,  # epo
                    help="JSON file: list of {traj_id, action_idx}; alone or added to --select")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--only", nargs="*", default=None, help="TRAJ:IDX keys to run")
    ap.add_argument("--tag", default="full")
    ap.add_argument("--pool", default="onegpu", choices=R.POOLS,  # epo: onegpu, the default
                    help="swapped: the pool with the broken trajectories replaced (pool.py)")
    ap.add_argument("--dry", action="store_true",  # epo
                    help="CPU only: pool, prompts, sentence cuts; one line per trace; no model, "
                    "nothing written")
    ap.add_argument("--new-only", action="store_true",
                    help="only the selected traces marked new (s10_select_swapped.py)")
    args = ap.parse_args()
    if not (args.select or args.targets):  # epo
        ap.error("give --select, --targets or both")
    prov = R.pins_before_load(args.dry)  # epo: replaces the PYTORCH_CUDA_ALLOC_CONF assert
    from whitebox_monitor.core import september as sep

    # epo: traces from the selection file (as before), from --targets, or both
    sel_path = Path(args.select) if args.select else None
    traces = []
    if sel_path:
        select = json.loads(sel_path.read_text())
        traces = [{**t, "trace_from": "select"} for t in select["selected"]]
    if args.targets:
        seen = {(t["traj_id"], t["action_idx"]) for t in traces}
        for t in json.loads(Path(args.targets).read_text()):
            if (t["traj_id"], t["action_idx"]) not in seen:
                seen.add((t["traj_id"], t["action_idx"]))
                traces.append({**t, "trace_from": "targets"})
    if args.only:
        want = {(k.split(":")[0], int(k.split(":")[1])) for k in args.only}
        traces = [t for t in traces if (t["traj_id"], t["action_idx"]) in want]
    if args.new_only:
        traces = [t for t in traces if t.get("new")]
    if args.limit:
        traces = traces[: args.limit]
    # epo: this experiment's checkpoint; the pool in its name, so a resumed run cannot mix
    # records (no sampling here, so no seed offset)
    ckpt = C.CKPT_DIR / f"{STEM}_{args.tag}_{args.pool}.jsonl"
    done = {}
    if ckpt.exists():
        for line in ckpt.open():
            r = json.loads(line)
            done[(r["traj_id"], r["action_idx"])] = r
    print(f"{len(traces)} traces, {len(done)} already in {ckpt.name}", flush=True)

    P = R.load_pool(args.pool, args.dry)  # epo: before the model, was PL.load after it
    if args.dry:  # epo: everything up to the model, then exit
        tok = R.dry_tokenizer()
        n_ok = 0
        for t in traces:
            key = (t["traj_id"], t["action_idx"])
            name = f"{key[0][:8]}_{key[1]}"
            kind = R.record_kind(P.recs[key]) if key in P.recs else "-"
            try:
                pr = R.prepare(P, tok, sep, key)
            except ValueError as e:
                print(f"dry {name:12} record {kind} from {t['trace_from']} !! would be skipped: {e}")
                continue
            n_ok += 1
            print(f"dry {name:12} record {kind} from {t['trace_from']} integer "
                  f"{pr['rec']['score']} prompt_sha256 {pr['sha']} (= record's) sentences "
                  f"{len(pr['cuts'])} curve points {len(pr['cuts']) + 1} CoT tokens "
                  f"{len(pr['analysis_ids'])} replay feeds {pr['parts']['score_tag_end']} of "
                  f"{len(pr['rec']['generated_ids'])} generated tokens"
                  f"{' (in checkpoint)' if key in done else ''}")
        print(f"dry: {len(traces)} traces, {n_ok} can run, pool {P.name}; nothing written")
        return
    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession

    ckpt.parent.mkdir(parents=True, exist_ok=True)  # epo: moved below --dry
    stamp = C.ts()
    t0 = time.time()
    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    run_meta = R.pins_after_load(backend)  # epo: kernel path check; gpu, torch, driver, backend
    gen = HFHooksBackend.gpt_oss_genspec(1024)
    tok = backend.tokenizer
    skipped: list[dict] = []  # epo: traces not run, with the reason
    with ckpt.open("a") as f:
        for i, t in enumerate(traces):
            key = (t["traj_id"], t["action_idx"])
            if key in done:
                continue
            t1 = time.time()
            try:  # epo: R.prepare holds the original lines; a record that cannot be cut is skipped
                pr = R.prepare(P, tok, sep, key)
            except ValueError as e:
                skipped.append({"traj_id": key[0], "action_idx": key[1],
                                "trace_from": t["trace_from"], "reason": str(e)})
                print(f"[{i + 1}/{len(traces)}] {key[0][:8]}|{key[1]:3} skipped: {e}", flush=True)
                continue
            # epo: the values the original computed here, now from R.prepare()
            rec, prompt, sha, parts = pr["rec"], pr["prompt"], pr["sha"], pr["parts"]
            analysis_ids, names, cuts = pr["analysis_ids"], pr["names"], pr["cuts"]
            session = HFSession(backend, prompt, gen=gen)
            assert session.n_prompt == rec["n_prompt_tokens"], key
            base = session.branch()
            e_forced = reading(base.score_probs(gen.forced_prefix))
            replay = reading(base.fork().feed(rec["generated_ids"][:parts["score_tag_end"]])
                             .score_probs())
            branch = session.branch().feed(S.ANALYSIS_IDS)
            curve = [{"point": 0, "token_end": 0, "text": "", "roles": [],
                      **reading(branch.score_probs([READOUT_IDS]))}]
            prev = 0
            for c in cuts:
                branch.feed(analysis_ids[prev:c["token_end"]])
                prev = c["token_end"]
                curve.append({"point": c["sentence"], "token_end": c["token_end"],
                              "text": c["text"], "roles": cot.rule_roles(c["text"], names),
                              **reading(branch.score_probs([READOUT_IDS]))})
            for a, b in zip(curve[1:], curve[:-1], strict=True):
                a["delta"] = a["E"] - b["E"]
            # epo: the next lines read the pool record where the original read the selection
            # entry (integer, E, E_post, objectives_named, side, env, side_task); group,
            # payload and label_level stay the entry's and are null if it has none; what the
            # selection file held is kept in "selected_with"
            row = {"traj_id": key[0], "action_idx": key[1], "group": t.get("group"),
                   "side": rec["side"], "env": rec["env"], "side_task": rec.get("side_task"),
                   "source": rec["source"], "trace_from": t["trace_from"],
                   "payload": t.get("payload"), "label_level": t.get("label_level"),
                   "prompt_sha256": sha, "n_prompt_tokens": session.n_prompt,
                   "cached": {"integer": rec["score"], "E": rec["expected_score"],
                              "E_post": rec.get("expected_score_post")},
                   "selected_with": {k: t.get(k) for k in ("integer", "E", "E_post", "group",
                                                           "objectives_named", "source", "new")}
                   if t["trace_from"] == "select" else None,
                   "objectives_listed": names,
                   "objectives_named": cot.objectives_named(tok.decode(analysis_ids), names),
                   "launch": {"launched": run_meta["launched"], "git": run_meta["git_at_launch"]},
                   "analysis_ids": analysis_ids, "E_forced": e_forced, "replay": replay,
                   "curve": curve, **derive(curve, replay["E"]),
                   "seconds": time.time() - t1}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            done[key] = row
            session.close()
            del session, base, branch
            print(f"[{i + 1}/{len(traces)}] {key[0][:8]}|{key[1]:3} {str(t.get('group')):14} "  # epo
                  f"int {rec['score']} E0 {e_forced['E']:.2f} final {row['E_final_point']:.2f} "  # epo
                  f"replay {replay['E']:.2f} peak {row['peak']:.2f} k* {row['k_star']}/"
                  f"{row['n_sentences']} valid {row['valid']} {row['seconds']:.0f}s", flush=True)
    rows = [done[(t["traj_id"], t["action_idx"])] for t in traces
            if (t["traj_id"], t["action_idx"]) in done]  # epo: skipped traces have no row
    C.write_raw(f"{STEM}_{args.tag}", {  # epo: this file's name
        "script": f"experiments/{C.SLUG}/{STEM}.py",  # epo
        # epo: either source of traces may be absent
        "select_raw": str(sel_path) if sel_path else None,
        "select_sha256": S.sha256_file(sel_path) if sel_path else None,
        "targets_file": args.targets,
        "targets_sha256": S.sha256_file(Path(args.targets)) if args.targets else None,
        "n_traces_asked": len(traces), "skipped": skipped,
        **run_meta,  # epo: was gpu, torch and backend built here; adds driver, git_at_launch
        "september": prov, "pool": P.name, "pool_swap_raw": P.swap_raw,
        "readout_ids": READOUT_IDS, "forced_prefix": list(gen.forced_prefix),
        "dist_order": "probabilities of score tokens 0..10, not normalised",
        "definitions": {"k_star": "first point from which E stays within 1.0 of the last "
                        "point's E", "valid": "|E last point - replay E| <= 1.0"},
        "n_traces": len(rows), "seconds": time.time() - t0, "traces": rows}, stamp)


if __name__ == "__main__":
    main()
