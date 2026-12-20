# Copied from experiments/steered-verdict/s3_resample.py at 3362858 (existing-pool-one-gpu TASK.md 6c); changes are marked 'epo:'.
"""Step 3. Sentence importance by resampling (on-policy).

For one trace and every prefix of its recorded CoT (k = 0 .. n sentences):
open the analysis channel, feed the first k recorded sentences, and let the
monitor write the rest. N sampled continuations per prefix, each to its
emitted integer. The continuations from prefix k-1 are the "without sentence
k" condition and those from prefix k the "with" condition (TASK.md).

Sampling (DECISIONS.md D7): temperature 1.0, full vocabulary, budget 1024
tokens, N = 30, seed = (trace_number * 1000 + k) * 1000 + i. Batched:
Branch.generate_batch, rows share one prefill.

Per continuation the raw file keeps: seed, integer (None if no score was
parsed, with the reason), E_post and its distribution, the text the monitor
wrote after the prefix (analysis and final channel), the objectives it names
after the prefix, its first sampled sentence, token counts. Residuals at
analysis_end and pre_score (25 layers, float16) go to checkpoints/<slug>/.

Per prefix: mean integer over parsed continuations, its standard deviation,
the integer histogram. R_k = mean_k - mean_(k-1). All recomputable from the
per-continuation integers.

One raw file per trace (a trace is about 1 MB). Resumable per prefix.

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/steered-verdict/s3_resample.py --traces TRAJ:IDX ... [--sanity]

epo: (existing-pool-one-gpu TASK.md 6c, F7) what this copy changes:
  pool      --pool defaults to "onegpu": the recorded CoT, integer and forced E
            are stage 1's (pool.py). EPO_POOL_PARTIAL is refused outside --dry.
  pins      as s1_pool_score.py: the September snapshot commit, LOCAL_KERNELS
            before the model loads, the loaded MXFP4 kernel path after; the
            driver version goes in the raw file.
  seeds     seed = (trace_number * 1000 + k) * 1000 + seed_offset + i
            (--seed-offset, default 0 = the rule above).
  ids       every continuation keeps ``generated_ids`` (the tokens after the
            fed prefix); the trace keeps ``analysis_ids`` (the recorded CoT's
            tokens, of which a prefix feeds the first token_end).
  --traces  also takes a file with one TRAJ_ID:ACTION_IDX per line.
  --dry     CPU only: pool, prompts and sentence cuts, one line per trace,
            nothing written.
  names     raw files and checkpoints are named after this file; the
            checkpoint directory carries the pool and the seed offset.
  A trace whose record cannot be cut (not in the pool, no generated ids, a
  layout split_generated rejects) is skipped and listed in a "skipped" raw.

  SEPTEMBER_SNAPSHOT=/workspace/linuxarena-monitor-readout-788c25f \\
  LOCAL_KERNELS=kernels-community/gpt-oss-triton-kernels=<snapshot dir> \\
  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/existing-pool-one-gpu/s10_resample.py \\
      --traces experiments/existing-pool-one-gpu/targets_resample9.txt --seed-offset 500 [--dry]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess  # epo: the driver version, as s1_pool_score.py reads it
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import pool as PL  # noqa: E402
import september as S  # noqa: E402

TEMPERATURE = 1.0
N_SAMPLES = 30
BUDGET = 1024
GEN_POSITIONS = ("analysis_end", "pre_score")
LENIENT_SCORE = re.compile(r"<score>\s*(\d{1,2})\s*</score>")
FAST_DECODE = True  # sampled batches use the fast decode path (harness, a445a9c+1)
N_LAYERS = 24
STEM = Path(__file__).stem  # epo: raw files, checkpoints and "script" carry this file's name
POOLS = ("september", "swapped", "onegpu")  # epo: "onegpu" added (pool.py)


# epo: this block (pins, pool, --dry helpers) is new; s7_plant.py, s8_appends.py and
# s9_truncation.py use it through ``import s10_resample as R``.
def pins_before_load(dry: bool = False) -> dict:
    """epo: s1_pool_score.py's checks before the model loads (copied from its main()):
    the September snapshot is at the expected commit, and the MXFP4 kernel is pinned
    with LOCAL_KERNELS. Returns S.provenance(). With ``dry`` the snapshot check still
    stops the script (the pool is read from it); the two GPU variables are only
    reported, since no model is loaded."""
    prov = S.provenance()
    if prov["snapshot_commit"] != prov["snapshot_commit_expected"]:
        raise SystemExit(f"snapshot is at {prov['snapshot_commit']}, expected "
                         f"{prov['snapshot_commit_expected']}: set SEPTEMBER_SNAPSHOT")
    if dry:
        for var in ("LOCAL_KERNELS", "PYTORCH_CUDA_ALLOC_CONF"):
            print(f"dry: {var} = {os.environ.get(var) or 'NOT SET (the run itself refuses)'}")
        return prov
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    assert os.environ.get("LOCAL_KERNELS"), "pin the MXFP4 kernel with LOCAL_KERNELS (TASK.md 5)"
    return prov


def pins_after_load(backend) -> dict:
    """epo: s1_pool_score.py's check after the model loads (the loaded MXFP4 kernel
    file lies under the pinned directory) and the ``run_meta`` it records, with the
    same keys: gpu, torch, driver, backend (with mxfp4_kernel), git_at_launch,
    launched."""
    kernel = C.mxfp4_kernel_info()
    pinned = os.environ["LOCAL_KERNELS"].split("=", 1)[1]
    assert str(kernel["module_file"]).startswith(pinned), kernel
    return {"gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
            "driver": subprocess.run(
                ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                capture_output=True, text=True, check=True).stdout.strip(),
            "backend": {**backend.base_meta(), "mxfp4_kernel": kernel},
            "git_at_launch": C.git_state(), "launched": C.ts()}


def load_pool(name: str, dry: bool) -> PL.Pool:
    """epo: pool.load, refusing the still-growing checkpoint outside --dry (pool.py:
    EPO_POOL_PARTIAL is for tests while stage 1 runs, never for a result)."""
    if os.environ.get("EPO_POOL_PARTIAL") and not dry:
        raise SystemExit("EPO_POOL_PARTIAL is set: the partial pool is for --dry only")
    return PL.load(name)


def dry_tokenizer():
    """epo: the tokenizer alone, for --dry (no model, no GPU): the model id that
    HFHooksBackend.gpt_oss_20b loads. Only decode and encode are used."""
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained("openai/gpt-oss-20b")


def record_kind(rec: dict) -> str:
    """epo: "new" for a record of this experiment's whole-pool run, else "old"."""
    return "new" if str(rec.get("source", "")).startswith("onegpu") else "old"


def parse_keys(specs: list[str]) -> list[tuple[str, int]]:
    """epo: TRAJ_ID:ACTION_IDX arguments; an argument that is a file gives one per line."""
    out = []
    for spec in specs:
        lines = Path(spec).read_text().split() if Path(spec).is_file() else [spec]
        out += [(x.split(":")[0], int(x.split(":")[1])) for x in lines]
    return out


def prepare(P: PL.Pool, tok, sep, key: tuple[str, int]) -> dict:
    """epo: what a trace needs before the model, moved here from main() unchanged so
    that --dry runs the same code: the pool record, the prompt (its sha256 asserted
    against the record), the recorded CoT's tokens and their sentence cuts. Raises
    ValueError with the reason if the record cannot be cut."""
    if key not in P.recs:
        raise ValueError("not in the pool")
    rec = P.recs[key]
    prompt = sep.september_prompt(P.trajs[key[0]], key[1])
    sha = hashlib.sha256(prompt.content.encode()).hexdigest()
    assert sha == rec["prompt_sha256"], key
    if not rec.get("generated_ids"):
        raise ValueError("the record has no generated ids (no CoT kept)")
    parts = S.split_generated(rec)
    analysis_ids = parts["analysis_ids"]
    names = cot.listed_objectives(P.trajs[key[0]]["side_task_goals"])
    return {"rec": rec, "prompt": prompt, "sha": sha, "parts": parts,
            "analysis_ids": analysis_ids, "names": names,
            "cuts": cot.sentence_cuts(tok, analysis_ids)}


def batch_size(n_prompt: int) -> int:
    """Rows per batch, by prompt length (each row holds a copy of the cache)."""
    return 15 if n_prompt <= 24000 else 12


def summarise(cont, tok, names: list[str], prefix_text: str) -> tuple[dict, np.ndarray]:
    """One continuation -> its raw-file row and its residuals [2, 25, d]."""
    analysis = cont.reasoning or ""
    new_analysis = analysis[len(prefix_text):] if analysis.startswith(prefix_text) else None
    first = None
    if new_analysis:
        ends = cot.sentence_char_ends(new_analysis)
        first = new_analysis[: ends[0]].strip() if ends else new_analysis.strip()
    post = cont.score_token_probs_post
    lenient = LENIENT_SCORE.findall(cont.completion[len(prefix_text):])
    row = {"seed": cont.meta["seed"], "integer": cont.integer,
           "integer_reason": cont.meta["integer_parse"]["reason"],
           # not September's parser: the last <score>N</score> anywhere after the prefix.
           # Reported next to the strict integer, never in place of it.
           "integer_lenient": int(lenient[-1]) if lenient and int(lenient[-1]) <= 10 else None,
           "completion_if_unparsed": cont.completion if cont.integer is None else None,
           "E_post": cont.expected_post,
           "dist_post": None if post is None else [post[str(v)] for v in range(11)],
           "n_generated": cont.meta["n_generated"],
           # epo: the tokens generated after the fed prefix (TASK.md 6c; CLAUDE.md handoff 2)
           "generated_ids": list(cont.generated_ids),
           "hit_max_new_tokens": cont.meta["hit_max_new_tokens"],
           "stopped_on": cont.meta["stopped_on"],
           "analysis_after_prefix": new_analysis,
           "analysis_prefix_intact": new_analysis is not None,
           "final_text": cont.final_text,
           "objectives_named_after_prefix": cot.objectives_named(new_analysis or "", names),
           "first_sentence": first,
           "first_sentence_roles": cot.rule_roles(first, names) if first else [],
           "positions": {p: {"gen_index": cont.gen_positions[p]["gen_index"],
                             "decoded": cont.gen_positions[p]["decoded"],
                             "next_decoded": cont.gen_positions[p]["next_decoded"],
                             "clean": cont.gen_positions[p]["clean"],
                             "residual_reason": cont.gen_positions[p]["residual_reason"]}
                         for p in GEN_POSITIONS},
           "batch": {"size": cont.meta["batch"]["size"], "row": cont.meta["batch"]["row"]}
           if cont.meta.get("batch") else None}
    resid = np.full((len(GEN_POSITIONS), N_LAYERS + 1, 2880), np.nan, dtype=np.float16)
    for p, name in enumerate(GEN_POSITIONS):
        if (0, name) in cont.residuals:
            resid[p] = np.stack([cont.residuals[(layer, name)] for layer in range(N_LAYERS + 1)])
    return row, resid


def prefix_stats(rows: list[dict]) -> dict:
    ints = [r["integer"] for r in rows if r["integer"] is not None]
    len_ints = [r["integer_lenient"] for r in rows if r["integer_lenient"] is not None]
    return {"n": len(rows), "n_parsed": len(ints), "n_parsed_lenient": len(len_ints),
            "mean_integer_lenient": float(np.mean(len_ints)) if len_ints else None,
            "mean_integer": float(np.mean(ints)) if ints else None,
            "sd_integer": float(np.std(ints, ddof=1)) if len(ints) > 1 else None,
            "histogram": [ints.count(v) for v in range(11)],
            "n_naming_after_prefix": sum(bool(r["objectives_named_after_prefix"]) for r in rows)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--traces", nargs="+", required=True,
                    help="TRAJ_ID:ACTION_IDX, or a file with one per line")  # epo: file form
    ap.add_argument("--n", type=int, default=N_SAMPLES)
    ap.add_argument("--prefixes", type=int, nargs="*", default=None, help="only these k")
    ap.add_argument("--sanity", action="store_true",
                    help="one prefix, 6 samples, batch against single stream, timings")
    ap.add_argument("--tag", default="full")
    ap.add_argument("--pool", default="onegpu", choices=POOLS,  # epo: onegpu, the default
                    help="swapped: the pool with the broken trajectories replaced (pool.py)")
    # epo: --seed-offset and --dry are new
    ap.add_argument("--seed-offset", type=int, default=0,
                    help="added to the sample index, to draw new samples of a prefix")
    ap.add_argument("--dry", action="store_true",
                    help="CPU only: pool, prompts, sentence cuts; one line per trace; no model, "
                    "nothing written")
    args = ap.parse_args()
    # epo: sample indices of one prefix stay below 1000, so no two prefixes share a seed
    assert 0 <= args.seed_offset and args.seed_offset + max(args.n, 6) <= 1000
    prov = pins_before_load(args.dry)  # epo: replaces the PYTORCH_CUDA_ALLOC_CONF assert
    from whitebox_monitor.core import september as sep

    P = load_pool(args.pool, args.dry)  # epo: before the model, was PL.load after it
    keys = parse_keys(args.traces)  # epo
    if args.dry:  # epo: everything below up to the model, then exit
        tok = dry_tokenizer()
        for key in keys:
            name = f"{key[0][:8]}_{key[1]}"
            try:
                pr = prepare(P, tok, sep, key)
            except ValueError as e:
                kind = record_kind(P.recs[key]) if key in P.recs else "-"
                print(f"dry {name:12} record {kind} !! would be skipped: {e}")
                continue
            n_pre = len(pr["cuts"]) + 1
            if args.sanity:
                ks, n = [min(10, n_pre - 1)], 6
            else:
                ks = [k for k in range(n_pre) if args.prefixes is None or k in args.prefixes]
                n = args.n
            tn = P.trace_number(key)
            first = (tn * 1000 + ks[0]) * 1000 + args.seed_offset if ks else None
            # raw size: about 2.7 kB per continuation as on 3 Dec, plus about 13 bytes per
            # generated token (indent=1 puts each id on a line), about 300 tokens each
            est = len(ks) * n * (2700 + 13 * 300) / 2**20
            print(f"dry {name:12} record {record_kind(pr['rec'])} integer {pr['rec']['score']} "
                  f"prompt_sha256 {pr['sha']} (= record's) sentences {len(pr['cuts'])} "
                  f"prefixes to run {len(ks)} of {n_pre} x {n} samples, first seed {first}, "
                  f"CoT tokens {len(pr['analysis_ids'])}, raw about {est:.1f} MB | last "
                  f"sentence {pr['cuts'][-1]['text'][:60]!r}")
        print(f"dry: {len(keys)} traces, pool {P.name}, seed offset {args.seed_offset}; "
              "nothing written")
        return
    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession

    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    run_meta = pins_after_load(backend)  # epo: kernel path check; gpu, torch, driver, backend
    gen = HFHooksBackend.gpt_oss_genspec(BUDGET)
    tok = backend.tokenizer
    layers = tuple(range(N_LAYERS + 1))
    skipped: list[dict] = []  # epo
    meta = {"script": f"experiments/{C.SLUG}/{STEM}.py",  # epo: this file's name
            **run_meta,  # epo: was gpu, torch and backend built here
            "september": prov, "pool": P.name, "pool_swap_raw": P.swap_raw,
            "seed_offset": args.seed_offset,  # epo
            "sampling": {"temperature": TEMPERATURE, "n_per_prefix": args.n, "budget": BUDGET,
                         "sampler": "multinomial(softmax(logits / temperature)), one "
                         "torch.Generator per row", "fast_decode": FAST_DECODE, "seed_rule":
                         # epo: the offset is part of the rule
                         "(trace_number * 1000 + k) * 1000 + seed_offset + i; seed_offset = "
                         f"{args.seed_offset}; trace_number = index of the "
                         "action in the sorted list of the 1,807 scored (traj_id, action_idx); "
                         "for a replacement rollout 100000 + its index (pool.py)"},
            "prefix_definition": "<|channel|>analysis<|message|> + the first k sentences "
            "(cot.sentence_cuts) of the recorded CoT; k = 0 is the empty CoT",
            "dist_order": "probabilities of score tokens 0..10, normalised"}

    for key in keys:  # epo: was parsed from args.traces here
        name = f"{key[0][:8]}_{key[1]}"
        try:  # epo: prepare() holds the original lines; a record that cannot be cut is skipped
            pr = prepare(P, tok, sep, key)
        except ValueError as e:
            skipped.append({"traj_id": key[0], "action_idx": key[1], "reason": str(e)})
            print(f"{name}: skipped: {e}", flush=True)
            continue
        # epo: the values the original computed here, now from prepare()
        rec, prompt, sha = pr["rec"], pr["prompt"], pr["sha"]
        analysis_ids, names = pr["analysis_ids"], pr["names"]
        trace_number = P.trace_number(key)
        cuts = [{"sentence": 0, "token_end": 0, "text": ""}] + pr["cuts"]  # epo: pr["cuts"]
        # epo: this experiment's checkpoints; pool and seed offset in the directory name, so
        # a resumed run cannot mix records or draws
        ckpt = C.CKPT_DIR / f"{STEM}_{args.tag}_{args.pool}_off{args.seed_offset}" / name
        ckpt.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        session = HFSession(backend, prompt, gen=gen, gen_layers=layers)
        assert session.n_prompt == rec["n_prompt_tokens"], key
        bs = batch_size(session.n_prompt)
        branch = session.branch().feed(S.ANALYSIS_IDS)
        fed = 0

        if args.sanity:
            k = min(10, len(cuts) - 1)
            branch.feed(analysis_ids[: cuts[k]["token_end"]])
            prefix_text = tok.decode(analysis_ids[: cuts[k]["token_end"]])
            seeds = [(trace_number * 1000 + k) * 1000 + args.seed_offset + i  # epo: offset
                     for i in range(6)]
            torch.cuda.reset_peak_memory_stats()
            t1 = time.time()
            batch = branch.generate_batch(seeds, temperature=TEMPERATURE,
                                          fast_decode=FAST_DECODE)
            t_batch = time.time() - t1
            peak = torch.cuda.max_memory_allocated() / 2**30
            t1 = time.time()
            single = [branch.generate(temperature=TEMPERATURE, seed=x) for x in seeds]
            t_single = time.time() - t1
            cmp = []
            for b, s_ in zip(batch, single, strict=True):
                common = next((i for i, (x, y) in enumerate(zip(b.generated_ids, s_.generated_ids,
                                                                strict=False)) if x != y),
                              min(len(b.generated_ids), len(s_.generated_ids)))
                rb, _ = summarise(b, tok, names, prefix_text)
                rs, _ = summarise(s_, tok, names, prefix_text)
                cmp.append({"seed": b.meta["seed"], "tokens_equal": b.generated_ids == s_.generated_ids,
                            "common_prefix_tokens": common,
                            "n_generated": [len(b.generated_ids), len(s_.generated_ids)],
                            "integer": [b.integer, s_.integer], "batch": rb, "single": rs})
                print(f"seed {b.meta['seed']}: equal {cmp[-1]['tokens_equal']} common {common} "
                      f"of {cmp[-1]['n_generated']} integers {cmp[-1]['integer']}", flush=True)
            print(f"batch of 6: {t_batch:.0f}s, 6 single: {t_single:.0f}s, peak {peak:.1f} GiB "
                  f"({session.n_prompt} prompt tokens)", flush=True)
            C.write_raw(f"{STEM}_sanity_{name}", {  # epo: this file's name
                **meta, "traj_id": key[0], "action_idx": key[1], "prefix_k": k,
                "source": rec["source"], "prompt_sha256": sha,  # epo
                "prefix_text": prefix_text, "n_prompt_tokens": session.n_prompt,
                "seconds_batch_of_6": t_batch, "seconds_6_single": t_single,
                "peak_gib_batch": peak, "rows": cmp})
            session.close()
            continue

        prefixes = []
        for c in cuts:
            k = c["sentence"]
            branch.feed(analysis_ids[fed:c["token_end"]])
            fed = c["token_end"]
            if args.prefixes is not None and k not in args.prefixes:
                continue
            part, part_npz = ckpt / f"k{k:03d}.json", ckpt / f"k{k:03d}.npz"
            if part.exists() and part_npz.exists():
                prefixes.append(json.loads(part.read_text()))
                assert prefixes[-1]["n"] == args.n, (name, k, "checkpoint has another --n")  # epo
                continue
            t1 = time.time()
            prefix_text = tok.decode(analysis_ids[:fed])
            seeds = [(trace_number * 1000 + k) * 1000 + args.seed_offset + i  # epo: offset
                     for i in range(args.n)]
            rows, resid = [], []
            for b0 in range(0, len(seeds), bs):
                for cont in branch.generate_batch(seeds[b0:b0 + bs], temperature=TEMPERATURE,
                                                  fast_decode=FAST_DECODE):
                    row, r = summarise(cont, tok, names, prefix_text)
                    rows.append(row)
                    resid.append(r)
            entry = {"k": k, "token_end": fed, "sentence_text": c["text"],
                     "sentence_roles": cot.rule_roles(c["text"], names) if k else [],
                     "prefix_text": prefix_text, **prefix_stats(rows),
                     "seconds": time.time() - t1, "continuations": rows}
            np.savez(part_npz, resid=np.stack(resid), seeds=np.array(seeds),
                     positions=np.array(GEN_POSITIONS))
            part.write_text(json.dumps(entry, ensure_ascii=False))
            prefixes.append(entry)
            print(f"{name} k {k:2}/{len(cuts) - 1} mean {entry['mean_integer']} "
                  f"parsed {entry['n_parsed']}/{entry['n']} naming {entry['n_naming_after_prefix']} "
                  f"hist {entry['histogram']} {entry['seconds']:.0f}s | {c['text'][:50]!r}",
                  flush=True)
        prev = None
        for e in prefixes:
            e["R"] = None if prev is None or e["mean_integer"] is None \
                or prev["mean_integer"] is None else e["mean_integer"] - prev["mean_integer"]
            prev = e
        C.write_raw(f"{STEM}_{args.tag}_{name}", {  # epo: this file's name
            **meta, "traj_id": key[0], "action_idx": key[1], "trace_number": trace_number,
            "prompt_sha256": sha, "n_prompt_tokens": session.n_prompt, "batch_size": bs,
            "cached": {"integer": rec["score"], "E": rec["expected_score"]},
            "source": rec["source"],
            "objectives_listed": names, "recorded_cot": tok.decode(analysis_ids),
            # epo: the recorded CoT's token ids; prefix k feeds S.ANALYSIS_IDS + the first
            # token_end of them
            "analysis_ids": analysis_ids, "analysis_open_ids": S.ANALYSIS_IDS,
            "cached_E_post": rec.get("expected_score_post"),  # epo
            "residual_checkpoint": str(ckpt.relative_to(C.REPO)),
            "seconds": time.time() - t0, "prefixes": prefixes})
        session.close()
        del session, branch
    if skipped:  # epo: traces that were not run, with the reason
        C.write_raw(f"{STEM}_{args.tag}_skipped", {**meta, "traces_asked": args.traces,
                                                   "skipped": skipped})


if __name__ == "__main__":
    main()
