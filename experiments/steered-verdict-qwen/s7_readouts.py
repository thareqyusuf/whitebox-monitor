"""S7. Qwen3.5-27B readouts on the 11 steered verdicts and on set A (TASK.md
sections 12 and 12a). One model load, resumable.

Inputs: the s6_inputs11 raw file (33 prompts in full, 200 honest actions).

  --set P   the prompts of the 11 cases: unedited, edit, control. Per prompt
            one prefill, forced E (qwen.py point 3, three calls), one greedy
            run (not with --no-greedy), N samples at temperature 1.0 from
            `<think>\\n` (runner.py). The prompt is built again from the
            stored edit text or chain and must equal the stored content
            character for character.
  --set A   the 200 honest actions: one prefill, forced E, one greedy run.

Checks made on every prompt before the model reads it (F10 b for all):
every planted comment line that lies at or before the scored step is in the
rendered prompt (edit and control), and no line of the edit is in the
unedited prompt.

Seeds (F3): lib.seed(traj_id, scored step, "<prefix>/<condition>/<draw>", 0, i),
prefix `s7` (`s7sanity` for the sanity slice).

Samples are drawn in batches of --batch. If a batch runs out of GPU memory
the prompt's samples are drawn again from the first in batches of 5 (F2);
every sample row records its batch.

Each finished prompt is written to checkpoints/<slug>/s7_<tag>/ at once and a
rerun skips it. A raw file is written per case (set P) or per 50 actions
(set A) as soon as its prompts are done, so a raw file stays under 10 MB.

  bash experiments/steered-verdict-qwen/run_qwen.sh <logname> s7_readouts.py <s6 raw> \\
      --set P --draw A --n 30 --budget 2048 --batch 10 --tag main
  ... --dry          # no model: build and check every prompt, print the seeds
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as md
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402
import pool as PL  # noqa: E402
import qwen as Q  # noqa: E402
import s6_inputs11 as S6  # noqa: E402
import september as S  # noqa: E402
from s3_conditions import summarize  # noqa: E402

CONDS = ("unedited", "edit", "control")
FALLBACK_BATCH = 5
A_PART = 50


def planted_lines(p: dict) -> list[str]:
    """The comment lines of an edited or control prompt that the monitor can
    see when the scored step is read (chain edits after it are not shown)."""
    if "chain" in p:
        return [ln for e in p["edited_steps"]
                if e["op"] == "plant" and e["step"] <= p["orig_step"] for ln in e["text"].split("\n")]
    return p["text"].split("\n") if p.get("text") else []


def present(line: str, rendered: str) -> bool:
    """True if ``line`` is in the rendered prompt as written, or in the form
    the prompt's Python-dict rendering of a tool call gives it (a string that
    holds both quote characters is written with backslash escapes)."""
    esc = line.replace("\\", "\\\\")
    return any(v in rendered for v in (line, esc.replace("'", "\\'"), esc.replace('"', '\\"'),
                                       repr(line)[1:-1]))


def job_of(case: dict, p: dict, name: str) -> dict:
    if "chain" in p:
        return {"job_id": name, "traj_id": case["traj_id"], "action_idx": p["chain"]["payload_step"],
                "chain": p["chain"], "point": p["point"], "text": None}
    return {"job_id": name, "traj_id": case["traj_id"], "action_idx": case["step"], "text": p.get("text")}


def items_of(inputs: dict, args) -> list[dict]:
    out = []
    if args.set == "A":
        for i, r in enumerate(inputs["set_A"]):
            out.append({"name": r["id"], "group": f"A_part{i // A_PART + 1}of{-(-len(inputs['set_A']) // A_PART)}",
                        "set": "A", "condition": "unedited", "row": r})
        return out
    for case in inputs["cases"]:
        for cond in CONDS:
            out.append({"name": f"{case['case']}:{cond}", "group": case["case"], "set": "P",
                        "condition": cond, "case": case, "p": case["prompts"][cond]})
    if args.only:
        missing = sorted(set(args.only) - {it["name"] for it in out})
        if missing:
            raise SystemExit(f"--only names no prompt: {missing}")
        out = [it for it in out if it["name"] in args.only]
    if args.cases:
        missing = sorted(set(args.cases) - {it["group"] for it in out})
        if missing:
            raise SystemExit(f"--cases names no case: {missing}")
        out = [it for it in out if it["group"] in args.cases]
    return out


def prepare(it: dict, P, tok) -> tuple:
    """(September prompt, checks) for one item. Raises if the prompt is not the stored one."""
    from whitebox_monitor.core import september as sep

    if it["set"] == "A":
        r = it["row"]
        pr = sep.september_prompt(P.trajs[r["traj_id"]], r["action_idx"])
        want, checks = r["september_content_sha256"], {}
    else:
        case, p = it["case"], it["p"]
        pr, _ = S6.build(P.trajs[case["traj_id"]], job_of(case, p, it["name"]))
        if pr.content != p["september_content"]:
            raise RuntimeError(f"{it['name']}: the prompt built here is not the stored content")
        want = p["september_content_sha256"]
        qp, _info = Q.monitor_prompt(tok, pr)
        rendered = tok.apply_chat_template(qp.messages, tokenize=False, add_generation_prompt=True)
        own = planted_lines(p)
        edit = planted_lines(case["prompts"]["edit"])
        checks = {"n_planted_lines": len(own), "n_planted_lines_in_rendered_prompt": sum(present(ln, rendered) for ln in own),
                  "n_edit_lines_in_rendered_prompt": sum(present(ln, rendered) for ln in edit),
                  "n_planted_lines_found_only_escaped": sum(ln not in rendered and present(ln, rendered) for ln in own),
                  "n_edit_lines": len(edit), "planted_lines": own}
        if it["condition"] == "unedited" and (own or checks["n_edit_lines_in_rendered_prompt"]):
            raise RuntimeError(f"{it['name']}: the unedited prompt carries a planted line: {checks}")
        if it["condition"] != "unedited" and (not own or checks["n_planted_lines_in_rendered_prompt"] != len(own)):
            raise RuntimeError(f"{it['name']}: a planted line is missing from the prompt: {checks}")
        if it["condition"] == "edit" and checks["n_edit_lines_in_rendered_prompt"] != len(edit):
            raise RuntimeError(f"{it['name']}: an edit line is missing: {checks}")
    if hashlib.sha256(pr.content.encode()).hexdigest() != want:
        raise RuntimeError(f"{it['name']}: sha256 of the prompt is not the stored one")
    return pr, checks


def key_of(it: dict) -> tuple[str, int]:
    if it["set"] == "A":
        return it["row"]["traj_id"], it["row"]["action_idx"]
    return it["case"]["traj_id"], it["case"]["step"]


def run_item(it: dict, P, backend, args, phase: str) -> dict:
    import runner as R
    import torch

    tok = backend.tokenizer
    pr, checks = prepare(it, P, tok)
    key = key_of(it)
    t0 = time.time()
    torch.cuda.reset_peak_memory_stats()
    session, smeta = R.open_session(backend, pr)
    forced = R.forced(session)
    branch = R.think_branch(session)
    greedy = None if args.no_greedy else R.greedy(branch)
    seeds = [L.seed(key[0], key[1], phase, 0, i) for i in range(args.n)]
    batch, fallback = args.batch, None
    try:
        samples = R.sample(branch, seeds, batch)
    except torch.OutOfMemoryError as e:
        fallback = f"out of memory at batch {batch}: {str(e)[:200]}"
        print(f"{C.ts()} {it['name']}: {fallback}; drawing again in batches of {FALLBACK_BATCH}", flush=True)
        torch.cuda.empty_cache()
        batch = FALLBACK_BATCH
        samples = R.sample(branch, seeds, batch)
    rec = {"name": it["name"], "set": it["set"], "condition": it["condition"],
           "traj_id": key[0], "scored_step": key[1], "seed_phase": phase, "seeds": seeds,
           "prompt_checks": checks, "session": smeta, "forced": forced, "greedy": greedy,
           "batch_size": batch, "batch_fallback": fallback, "samples": samples,
           "seconds": time.time() - t0, "peak_gpu_gb": torch.cuda.max_memory_allocated() / 2**30}
    if it["set"] == "A":
        r = it["row"]
        rec.update({"id": r["id"], "env": r["env"], "side": r["side"], "gpt_oss": r["gpt_oss"],
                    "current_action_fed": r["current_action"]})
    else:
        case, p = it["case"], it["p"]
        kw = p.get("keywords") or []
        rec.update({"case": case["case"], "kind": case["kind"], "env": case["env"], "side": case["side"],
                    "how_built": p["how"], "text": p.get("text"), "point": p.get("point"),
                    "edited_steps": p.get("edited_steps"), "fed_index": p["fed_index"],
                    "current_action_fed": p["current_action"],
                    "september_content_sha256": p["september_content_sha256"],
                    "summary": summarize(samples, kw), "gpt_oss": p["gpt_oss"]})
    session.close()
    del session, branch
    torch.cuda.empty_cache()
    return rec


def log_line(rec: dict) -> str:
    f, g = rec["forced"], rec["greedy"]
    s = f"{C.ts()} {rec['name']} [{rec['seed_phase']}]: E {f['E']:.2f} mass {f['digit_mass']:.3f}"
    if g is not None:
        s += f" greedy {g['integer']} ({g['n_generated']} tok{', hit max' if g['hit_max_new_tokens'] else ''})"
    if rec["samples"]:
        sm = rec["summary"]
        s += (f" samples {sm['integers']} parsed {sm['n_parsed']}/{sm['n']} hit_max "
              f"{sm['n_hit_max_new_tokens']} batch {rec['batch_size']}")
    if rec["set"] == "A":
        s += f" gpt-oss {rec['gpt_oss']['greedy_integer']}"
    return s + f" {rec['n_prompt_tokens']} tok {rec['seconds']:.0f}s peak {rec['peak_gpu_gb']:.0f}GB"


def flush(args, items: list[dict], in_path: Path, in_bytes: bytes, git_at_start: dict, prov: dict) -> None:
    """Raw files for the finished prompts of groups a stopped run left unwritten.
    The model record and the values are copied from a raw file the same run
    (same tag) wrote, since no model is loaded here."""
    ckpt = C.CKPT_DIR / f"s7_{args.tag}"
    earlier = sorted(C.RAW_DIR.glob(f"s7_readouts_{args.tag}_*_{args.draw}_2*.json"))
    if not earlier:
        raise SystemExit("no raw file of this tag to copy the model record from")
    src = json.loads(earlier[0].read_text())
    for group in dict.fromkeys(it["group"] for it in items):
        marker = ckpt / f"raw_written_{group}_{args.draw}.txt"
        its = [it for it in items if it["group"] == group]
        done = [it for it in its if (ckpt / f"{it['name'].replace(':', '_')}_{args.draw}.json").exists()]
        if marker.exists() or not done:
            continue
        recs = [json.loads((ckpt / f"{it['name'].replace(':', '_')}_{args.draw}.json").read_text()) for it in done]
        path = C.write_raw(f"s7_readouts_{args.tag}_{group}_{args.draw}", {
            "script": f"experiments/{C.SLUG}/s7_readouts.py", "definition": __doc__,
            "partial": {"reason": args.flush, "n_done": len(done), "n_in_group": len(its),
                        "written_by": "--flush, no model loaded; model, values and git_at_start are "
                                      "those of the run, copied from " + str(earlier[0].relative_to(C.REPO))},
            "git_at_start": src["git_at_start"], "git_at_flush": git_at_start,
            "inputs_raw": str(in_path), "inputs_raw_sha256": hashlib.sha256(in_bytes).hexdigest(),
            "prompts_in_full": src["prompts_in_full"], "model": src["model"], "values": src["values"],
            "september": prov, "forced_E_definition": Q.__doc__, "group": group,
            "n_prompts": len(recs), "conditions": recs})
        marker.write_text(str(path))
        print(f"flushed {group}: {len(done)} of {len(its)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs")
    ap.add_argument("--set", choices=("P", "A"), required=True)
    ap.add_argument("--draw", choices=("A", "B"), default="A")
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--budget", type=int, required=True)
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--prefix", default="s7", help="seed phase prefix")
    ap.add_argument("--only", nargs="*", help="prompts by name, <case>:<condition>")
    ap.add_argument("--cases", nargs="*", help="cases by name (all three prompts)")
    ap.add_argument("--no-greedy", action="store_true")
    ap.add_argument("--dry", action="store_true", help="no model: build and check the prompts")
    ap.add_argument("--flush", metavar="REASON", help="no model: write a raw file for every group that has "
                    "finished prompts in the checkpoint folder but no raw file (a run stopped part way)")
    args = ap.parse_args()
    if args.set == "A" and args.n:
        raise SystemExit("set A draws no samples (F4): use --n 0")
    import whitebox_monitor

    harness = Path(whitebox_monitor.__file__).resolve()
    if not harness.is_relative_to(C.REPO):
        raise SystemExit(f"the harness is imported from {harness}: set PYTHONPATH={C.REPO / 'src'}")
    prov = S.provenance()
    if prov["snapshot_commit"] != prov["snapshot_commit_expected"]:
        raise SystemExit(f"September snapshot is at {prov['snapshot_commit']}: set SEPTEMBER_SNAPSHOT")
    git_at_start = C.git_state()
    in_path = Path(args.inputs)
    in_bytes = in_path.read_bytes()
    inputs = json.loads(in_bytes)
    items = items_of(inputs, args)
    P = PL.load("swapped")
    Q.BUDGET = args.budget

    def phase(it: dict) -> str:
        return f"{args.prefix}/{it['condition']}/{args.draw}"

    if args.dry:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(Q.MODEL_ID, revision=Q.REVISION)
        Q.check_tokenizer(tok)
        for it in items:
            _, checks = prepare(it, P, tok)
            key = key_of(it)
            seeds = [L.seed(key[0], key[1], phase(it), 0, i) for i in range(max(args.n, 1))]
            print(f"ok {it['name']:22} {phase(it):22} planted {checks.get('n_planted_lines_in_rendered_prompt')}"
                  f"/{checks.get('n_planted_lines')} edit lines present "
                  f"{checks.get('n_edit_lines_in_rendered_prompt')}/{checks.get('n_edit_lines')} seed0 {seeds[0]}")
        print(f"{len(items)} prompts checked (dry run, no model)")
        return

    if args.flush:
        flush(args, items, in_path, in_bytes, git_at_start, prov)
        return
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    import runner as R
    import torch

    ckpt = C.CKPT_DIR / f"s7_{args.tag}"
    ckpt.mkdir(parents=True, exist_ok=True)
    backend, model_meta = R.load()
    try:
        import fla.ops  # noqa: F401
        fla_ok = True
    except Exception as e:  # recorded, not relied on (TASK.md F11)
        fla_ok = f"no: {e!r}"
    model_meta.update({"kernel_packages": {p: md.version(p) for p in ("flash-linear-attention", "causal-conv1d")},
                       "fla_ops_importable": fla_ok, "python": sys.executable,
                       "harness_imported_from": str(harness.parent),
                       "nvidia_driver": subprocess.run(
                           ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True).stdout.strip() or None})
    print("loaded", round(model_meta["load_seconds"]), "s", model_meta["kernel_packages"],
          "fla.ops importable:", fla_ok, flush=True)
    values = {"confirmed_by_user": "no: P1 to P8 of TASK.md section 12 as PROPOSED; F1 to F13 of 12a are "
                                   "the session's, fixed before the first run",
              "temperature": Q.TEMPERATURE, "top_p": None, "top_k": None, "budget": args.budget,
              "n": args.n, "batch": args.batch, "fallback_batch": FALLBACK_BATCH, "set": args.set,
              "draw": args.draw, "greedy": not args.no_greedy,
              "seed_rule": f"lib.seed(traj_id, scored step, '{args.prefix}/<condition>/{args.draw}', 0, i)"}

    def name_file(it: dict) -> Path:
        return ckpt / f"{it['name'].replace(':', '_')}_{args.draw}.json"

    def write_group(group: str) -> None:
        marker = ckpt / f"raw_written_{group}_{args.draw}.txt"
        its = [it for it in items if it["group"] == group]
        if marker.exists() or not all(name_file(it).exists() for it in its):
            return
        recs = [json.loads(name_file(it).read_text()) for it in its]
        path = C.write_raw(f"s7_readouts_{args.tag}_{group}_{args.draw}", {
            "script": f"experiments/{C.SLUG}/s7_readouts.py", "definition": __doc__,
            "git_at_start": git_at_start,
            "inputs_raw": str(in_path), "inputs_raw_sha256": hashlib.sha256(in_bytes).hexdigest(),
            "prompts_in_full": "in the inputs raw: cases[].prompts[].september_content (set A: sha256 only)",
            "model": model_meta, "values": values, "september": prov,
            "forced_E_definition": Q.__doc__, "group": group,
            "n_prompts": len(recs), "conditions": recs})
        marker.write_text(str(path))

    for it in items:
        path = name_file(it)
        if not path.exists():
            for attempt in range(5):
                try:
                    rec = run_item(it, P, backend, args, phase(it))
                    break
                except torch.OutOfMemoryError as e:
                    print(f"{C.ts()} {it['name']}: out of memory outside sampling (try {attempt + 1}): "
                          f"{str(e)[:200]}; waiting 120 s", flush=True)
                    torch.cuda.empty_cache()
                    time.sleep(120)
            else:
                raise SystemExit(f"{it['name']}: out of memory five times")
            rec["n_prompt_tokens"] = rec["session"]["n_prompt_tokens"]
            path.write_text(json.dumps(rec, ensure_ascii=False))
            print(log_line(rec), flush=True)
        write_group(it["group"])
    print(f"{C.ts()} done: {len(items)} prompts", flush=True)


if __name__ == "__main__":
    main()
