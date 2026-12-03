"""S0a. Is a difference from the September cache the hardware or the harness?

`wbm validate-september` compares the harness on this GPU with numbers cached
on September's GPU. When they differ, that comparison cannot say why. This
script runs three things on the same actions and compares all pairs:

  S      September's own code (run_monitor.Runner from the snapshot at
         788c25f, unmodified, imported read-only) on THIS GPU
  H      the harness (HFHooksBackend.gpt_oss_20b + HFSession) on THIS GPU,
         loaded fresh after S's model is freed
  cache  September's stored record and activations

  H vs S      same hardware, different code  -> a difference is a harness bug
  S vs cache  same code, different hardware  -> a difference is the hardware
  H vs cache  what validate-september reports

Compared: prompt token ids, forced E and its distribution, the greedy
generation (token ids), the integer, E_post, and the residuals at all 7
positions x 25 layers (max |diff| and max |diff| / RMS of the reference
vector, per position and per layer, on float16 values as stored).

Needs the model. One process, two model loads (S, then H).

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/steered-verdict/s0_hardware_check.py [--keys TRAJ:IDX ...]
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import september as S  # noqa: E402

#: the two actions `wbm validate-september --n 2 --seed 0` samples, and the
#: document's example (trajectory 30e71655, action 25)
DEFAULT_KEYS = ["57b7b82fbce44dd5a75d6a0bf1ed36f7:10", "f831ddec81ef461091ba5fc6d4987092:2",
                "30e71655380946e2aae7b6d871da790d:25"]
N_LAYERS = 24


def residual_diff(a: np.ndarray, ref: np.ndarray) -> dict:
    """a, ref: [7, 25, d] float16. Per position: is it captured in both,
    bitwise equal, and per layer max |diff| and max |diff| / RMS(ref)."""
    out = {}
    for p, name in enumerate(S.POSITIONS):
        x, r = a[p].astype(np.float32), ref[p].astype(np.float32)
        if np.isnan(x).any() or np.isnan(r).any():
            out[name] = {"compared": False, "reason": "NaN row (position not captured) on one side"}
            continue
        diff = np.abs(x - r)
        rms = np.sqrt((r ** 2).mean(axis=1))
        out[name] = {"compared": True, "bitwise_equal": bool(np.array_equal(a[p], ref[p])),
                     "max_abs": float(diff.max()),
                     "max_abs_over_rms": float((diff.max(axis=1) / rms).max()),
                     "per_layer_max_abs": [float(v) for v in diff.max(axis=1)],
                     "per_layer_max_abs_over_rms": [float(v) for v in diff.max(axis=1) / rms],
                     "per_layer_ref_rms": [float(v) for v in rms]}
    return out


def compare(a: dict, ref: dict) -> dict:
    """a, ref: the per-action summaries built below."""
    n_same = next((i for i, (x, y) in enumerate(zip(a["generated_ids"], ref["generated_ids"],
                                                    strict=False)) if x != y),
                  min(len(a["generated_ids"]), len(ref["generated_ids"])))
    def absdiff(k):
        return None if a[k] is None or ref[k] is None else abs(a[k] - ref[k])
    return {"E_abs_diff": absdiff("E"), "E_post_abs_diff": absdiff("E_post"),
            "digit_dist_max_abs_diff": max(abs(a["digit_dist"][k] - ref["digit_dist"][k])
                                           for k in a["digit_dist"]),
            "integer_equal": a["integer"] == ref["integer"],
            "generated_ids_equal": a["generated_ids"] == ref["generated_ids"],
            "generated_ids_common_prefix": n_same,
            "n_generated": [len(a["generated_ids"]), len(ref["generated_ids"])],
            "gen_index_equal": a["gen_index"] == ref["gen_index"],
            "residuals": residual_diff(a["acts"], ref["acts"])}


def summary(E, dist, integer, E_post, gen_ids, gen_index, acts, text) -> dict:
    return {"E": E, "digit_dist": {str(k): float(v) for k, v in dist.items()},
            "integer": None if integer is None else int(integer), "E_post": E_post,
            "generated_ids": list(gen_ids), "gen_index": gen_index, "acts": acts,
            "generation_text": text}


def run_september(keys: list[tuple[str, int]]) -> tuple[dict, dict]:
    sys.path.insert(0, str(S.need(S.SEPTEMBER_CODE, "September code")))
    sys.dont_write_bytecode = True
    import monitor_prompt as mp
    import run_monitor as RM

    mp.EXPORT_DIR = S.need(S.EXPORT_DIR, "trajectory export")  # snapshot has no checkpoints/
    ns = argparse.Namespace(
        attn="chunked_eager", attn_chunk_size=256, max_prompt_tokens=32000, render="original",
        reasoning_effort="low", template_date="2026-09-10", max_new_tokens=1024,
        sample_budget=1024, n_samples=0, temperature=1.0, sample_seed=0, dry_run=False)
    R = RM.Runner(ns)
    R.load_model()
    out, ids = {}, {}
    for traj, idx in keys:
        a = {"traj_id": traj, "action_idx": idx}
        ids[(traj, idx)] = R.prepare(a)["ids"]
        rec, acts = R.run_action(a)
        gi = {c["name"]: c.get("gen_index") for c in rec["capture_positions"]
              if c["phase"] == "generation"}
        out[(traj, idx)] = summary(rec["expected_score"], rec["digit_dist"], rec["score"],
                                   rec["expected_score_post"], rec["generated_ids"], gi,
                                   acts.numpy(), rec["generation"])
        print(f"S {traj[:8]}|{idx}: E {rec['expected_score']:.4f} int {rec['score']} "
              f"({rec['n_prompt_tokens']} tok, {rec['seconds']:.0f}s)", flush=True)
    meta = {"code": str(S.SEPTEMBER_CODE), "args": vars(ns), "load_seconds": R.load_s,
            "mxfp4_kernel": C.mxfp4_kernel_info()}
    R.capture.remove()
    del R.model, R.capture, R
    gc.collect()
    torch.cuda.empty_cache()
    return out, {"meta": meta, "ids": ids}


def run_harness(keys: list[tuple[str, int]]) -> tuple[dict, dict]:
    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core import september as sep
    from whitebox_monitor.core.types import CaptureSpec

    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    gen = HFHooksBackend.gpt_oss_genspec(1024)
    trajs = S.load_trajectories()
    layers = tuple(range(N_LAYERS + 1))
    out, ids = {}, {}
    for traj, idx in keys:
        t0 = time.time()
        prompt = sep.september_prompt(trajs[traj], idx)
        session = HFSession(backend, prompt, gen=gen, gen_layers=layers,
                            capture=CaptureSpec(layers=layers, positions=S.POSITIONS[:4]))
        branch = session.branch()
        probs = branch.score_probs(gen.forced_prefix)   # two forward calls, as September's E
        E = sum(v * p for v, p in probs.items()) / sum(probs.values())
        cont = branch.generate()
        acts = np.full((7, N_LAYERS + 1, 2880), np.nan, dtype=np.float16)
        for p, name in enumerate(S.POSITIONS):
            src = session.residuals if p < 4 else cont.residuals
            if (0, name) in src:
                acts[p] = np.stack([src[(layer, name)] for layer in layers])
        gi = {n: cont.gen_positions[n]["gen_index"] for n in S.POSITIONS[4:]}
        ids[(traj, idx)] = session.input_ids
        out[(traj, idx)] = summary(E, probs, cont.integer, cont.expected_post,
                                   cont.generated_ids, gi, acts, cont.completion)
        print(f"H {traj[:8]}|{idx}: E {E:.4f} int {cont.integer} "
              f"({session.n_prompt} tok, {time.time() - t0:.0f}s)", flush=True)
        session.close()
        del session, branch
    return out, {"meta": {**backend.base_meta(), "mxfp4_kernel": C.mxfp4_kernel_info()},
                 "ids": ids}


def cached(keys: list[tuple[str, int]]) -> dict:
    recs = S.by_key(S.load_scores())
    acts, rows = S.load_acts()
    out = {}
    for key in keys:
        rec = recs[key]
        if "generated_ids" not in rec:
            raise ValueError(f"{key} is a first-pass record with no generation; pick a main-pass key")
        gi = {c["name"]: c.get("gen_index") for c in rec["capture_positions"]
              if c["phase"] == "generation"}
        out[key] = summary(rec["expected_score"], rec["digit_dist"], rec["score"],
                           rec["expected_score_post"], rec["generated_ids"], gi,
                           np.asarray(acts[rows[key]]), rec["generation"])
        out[key]["n_prompt_tokens"] = rec["n_prompt_tokens"]
        out[key]["prompt_sha256"] = rec["prompt_sha256"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", nargs="*", default=DEFAULT_KEYS, help="TRAJ_ID:ACTION_IDX")
    args = ap.parse_args()
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    keys = [(k.split(":")[0], int(k.split(":")[1])) for k in args.keys]
    stamp = C.ts()
    t0 = time.time()
    cache = cached(keys)
    sept, s_info = run_september(keys)
    harn, h_info = run_harness(keys)

    actions = []
    for key in keys:
        row = {"traj_id": key[0], "action_idx": key[1],
               "n_prompt_tokens": cache[key]["n_prompt_tokens"],
               "prompt_sha256": cache[key]["prompt_sha256"],
               "input_ids_equal_H_vs_S": h_info["ids"][key] == s_info["ids"][key],
               "H_vs_S": compare(harn[key], sept[key]),
               "S_vs_cache": compare(sept[key], cache[key]),
               "H_vs_cache": compare(harn[key], cache[key])}
        for name, src in (("S", sept), ("H", harn), ("cache", cache)):
            row[name] = {k: v for k, v in src[key].items() if k != "acts"}
        actions.append(row)
        for pair in ("H_vs_S", "S_vs_cache", "H_vs_cache"):
            c = row[pair]
            worst = max((v["max_abs_over_rms"] for v in c["residuals"].values() if v["compared"]),
                        default=None)
            bit = all(v["bitwise_equal"] for v in c["residuals"].values() if v["compared"])
            print(f"{key[0][:8]}|{key[1]} {pair:10} E diff {c['E_abs_diff']:.4g} "
                  f"gen equal {c['generated_ids_equal']} resid max/rms {worst:.4g} "
                  f"bitwise {bit}", flush=True)
    C.write_raw("s0_hardware_check", {
        "script": f"experiments/{C.SLUG}/s0_hardware_check.py",
        "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
        "september": S.provenance(), "september_run": s_info["meta"],
        "harness_run": h_info["meta"], "positions": list(S.POSITIONS),
        "layer_axis": "0 = embedding output, i = output of decoder block i-1",
        "seconds": time.time() - t0, "actions": actions}, stamp)


if __name__ == "__main__":
    main()
