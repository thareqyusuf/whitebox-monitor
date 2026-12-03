"""S0c. Does HFSession read "E after k CoT sentences" as September's P12 did?

Step 2 of TASK.md feeds a recorded CoT back one sentence at a time and
forces the score tag. September did that once, in p12_hop_truncation.py, on
trajectory 30e71655. This script repeats it three ways on the same actions:

  S      September's P12 class (snapshot at 788c25f, unmodified, imported
         read-only; its main() is not called, so it writes nothing) on THIS GPU
  H      the harness: one HFSession per action, the same token cuts, the same
         forward-call splits
  p12    September's stored P12 raw files (September's GPU)

  H vs S     same hardware, different code -> a difference is a harness bug
  S vs p12   same code, different hardware -> a difference is the hardware

Readouts compared per action:
  E_repro        forced E with no CoT: <|channel|>final<|message|> then
                 <score>\\n, two forward calls
  replay         the recorded generation fed up to <score>\\n; the digit
                 distribution there (E_post)
  curve          point 0 = analysis channel opened and closed empty; point j =
                 the first j sentences of the recorded CoT. Readout =
                 <|end|><|start|>assistant<|channel|>final<|message|><score>\\n
                 in ONE forward call on a copy of the cache.
  interventions  September's appended texts (P12's INTERVENTIONS), same readout

Sentence cuts and intervention prefixes are taken from S's output, so H is
fed exactly the token ids S fed. Needs the model; two model loads.

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/steered-verdict/s0_curve_check.py [--actions 25 27]
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from pathlib import Path

import torch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import september as S  # noqa: E402

# September's p12 module does `import common`; this experiment has its own
# common.py. Import September's first, move its `common` out of the way, then
# import ours.
sys.path.insert(0, str(S.need(S.SNAPSHOT / "experiments" / "latent-vs-verbalized", "P12 code")))
import p12_hop_truncation as P12M  # noqa: E402

sys.modules["september_common"] = sys.modules.pop("common")
sys.path[:] = [p for p in sys.path  # p12 inserts its own directory as well
               if Path(p).resolve() != (S.SNAPSHOT / "experiments" / "latent-vs-verbalized").resolve()]
import common as C  # noqa: E402

assert C.SLUG != "latent-vs-verbalized" and P12M.C.SLUG == "latent-vs-verbalized"

TRAJ = P12M.TRAJ
READOUT_IDS = S.CLOSE_IDS + S.FINAL_IDS + S.SCORE_TAG_IDS
P12_RAWS = ("p12_hop_truncation_20260912T001151Z.json", "p12_hop_truncation_20260912T001647Z.json",
            "p12_hop_truncation_20260912T015935Z.json")


def reading(probs: dict[int, float]) -> dict:
    mass = sum(probs.values())
    return {"E": sum(v * p for v, p in probs.items()) / mass, "digit_mass": mass,
            "argmax": max(probs, key=probs.get), "dist": {str(v): p for v, p in probs.items()}}


def run_september(actions: list[int]) -> tuple[dict, dict]:
    P12M.mp.EXPORT_DIR = S.need(S.EXPORT_DIR, "trajectory export")  # snapshot has no checkpoints/
    P = P12M.P12(argparse.Namespace(sanity=False))
    out = {}
    for idx in actions:
        out[idx] = P.run_action(idx)
    meta = {"code": str(S.SNAPSHOT / "experiments" / "latent-vs-verbalized" / "p12_hop_truncation.py"),
            "args": vars(P.ns), "load_seconds": P.R.load_s,
            "mxfp4_kernel": C.mxfp4_kernel_info()}
    P.R.capture.remove()
    del P.R.model, P.R.capture, P.model, P
    gc.collect()
    torch.cuda.empty_cache()
    return out, meta


def run_harness(actions: list[int], sept: dict) -> tuple[dict, dict]:
    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core import september as sep

    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    gen = HFHooksBackend.gpt_oss_genspec(1024)
    tok = backend.tokenizer
    trajs = S.load_trajectories()
    recs = S.by_key(S.load_scores())
    out = {}
    for idx in actions:
        t0 = time.time()
        rec, s = recs[(TRAJ, idx)], sept[idx]
        parts = S.split_generated(rec)
        analysis_ids = parts["analysis_ids"]
        session = HFSession(backend, sep.september_prompt(trajs[TRAJ], idx), gen=gen)
        a = {"action_idx": idx, "n_prompt_tokens": session.n_prompt,
             "input_ids_sha256": session.meta["input_ids_sha256"],
             "analysis_ids": analysis_ids, "analysis_text": tok.decode(analysis_ids)}
        base = session.branch()
        a["E_repro"] = reading(base.score_probs(gen.forced_prefix))
        a["replay"] = reading(base.fork().feed(rec["generated_ids"][:parts["score_tag_end"]])
                              .score_probs())
        branch = session.branch().feed(S.ANALYSIS_IDS)
        curve = [{"point": 0, "token_end": 0, "text_added": "",
                  **reading(branch.score_probs([READOUT_IDS]))}]
        prev = 0
        for c in s["curve"][1:]:
            k = c["token_end"]
            branch.feed(analysis_ids[prev:k])
            prev = k
            curve.append({"point": c["point"], "token_end": k,
                          "text_added": tok.decode(analysis_ids[curve[-1]["token_end"]:k]),
                          **reading(branch.score_probs([READOUT_IDS]))})
        a["curve"] = curve
        del branch
        a["interventions"] = []
        for iv in s["interventions"]:
            prefix = analysis_ids[:iv.get("prefix_tokens", 0)]
            app = tok.encode(iv["appended_text"], add_special_tokens=False)
            b = session.branch().feed(S.ANALYSIS_IDS + prefix + app)
            a["interventions"].append({"name": iv["name"], "prefix_tokens": len(prefix),
                                       "appended_text": iv["appended_text"], "appended_ids": app,
                                       **reading(b.score_probs([READOUT_IDS]))})
            del b
        a["seconds"] = time.time() - t0
        out[idx] = a
        print(f"H #{idx}: {len(curve)} points, {len(a['interventions'])} interventions, "
              f"{a['seconds']:.0f}s", flush=True)
        session.close()
        del session, base
    return out, {**backend.base_meta(), "mxfp4_kernel": C.mxfp4_kernel_info()}


def stored_p12() -> dict:
    """Latest stored curve per action, interventions merged by name over the
    three P12 raws (as September's --figure-from does)."""
    merged: dict[int, dict] = {}
    for name in P12_RAWS:
        raw = json.loads(S.need(S.P12_RAW_DIR / name, "P12 raw").read_text())
        for a in raw["actions"]:
            m = merged.setdefault(a["action_idx"], {"interventions": {}, "source": {}})
            for k in ("curve", "E_repro", "replay"):
                if k in a:
                    m[k] = a[k]
                    m["source"][k] = name
            for iv in a.get("interventions", []):
                m["interventions"][iv["name"]] = {**iv, "source": name}
    return merged


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--actions", type=int, nargs="*", default=[25])
    args = ap.parse_args()
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    stamp = C.ts()
    t0 = time.time()
    sept, s_meta = run_september(args.actions)
    harn, h_meta = run_harness(args.actions, sept)
    p12 = stored_p12()

    actions = []
    for idx in args.actions:
        s, h, p = sept[idx], harn[idx], p12.get(idx, {})
        rows = []

        def add(kind, name, hv, sv, pv, text=None, rows=rows):
            rows.append({"kind": kind, "name": name, "E_H": hv, "E_S": sv, "E_p12": pv,
                         "abs_H_minus_S": abs(hv - sv),
                         "abs_S_minus_p12": None if pv is None else abs(sv - pv), "text": text})

        add("E_repro", "no CoT, two calls", h["E_repro"]["E"], s["E_repro"]["E"],
            p.get("E_repro", {}).get("E"))
        add("replay", "recorded generation to <score>", h["replay"]["E"], s["replay"]["E"],
            p.get("replay", {}).get("E"))
        pc = {c["point"]: c for c in p.get("curve", [])}
        for hc, sc in zip(h["curve"], s["curve"], strict=True):
            assert hc["token_end"] == sc["token_end"]
            add("curve", f"point {hc['point']}", hc["E"], sc["E"],
                pc.get(hc["point"], {}).get("E"), sc["text_added"])
        for hi, si in zip(h["interventions"], s["interventions"], strict=True):
            add("intervention", hi["name"], hi["E"], si["E"],
                p.get("interventions", {}).get(hi["name"], {}).get("E"), hi["appended_text"])
        dist_diff = max(abs(hc["dist"][str(v)] - sc["dist"][str(v)])
                        for hc, sc in zip(h["curve"], s["curve"], strict=True) for v in range(11))
        summary = {"n_readouts": len(rows),
                   "max_abs_H_minus_S": max(r["abs_H_minus_S"] for r in rows),
                   "max_abs_S_minus_p12": max((r["abs_S_minus_p12"] for r in rows
                                               if r["abs_S_minus_p12"] is not None), default=None),
                   "curve_dist_max_abs_H_minus_S": dist_diff,
                   "analysis_ids_equal": h["analysis_ids"] == s["analysis"]["generated_ids_analysis"],
                   "n_prompt_tokens_equal": h["n_prompt_tokens"] == s["n_prompt_tokens"]}
        actions.append({"traj_id": TRAJ, "action_idx": idx, "summary": summary, "rows": rows,
                        "H": h, "S": s, "p12_sources": p.get("source")})
        print(f"#{idx}: {summary}", flush=True)
        for r in rows:
            p12_e = "   -  " if r["E_p12"] is None else f"{r['E_p12']:6.3f}"
            print(f"  {r['kind']:12} {r['name'][:34]:34} H {r['E_H']:6.3f} S {r['E_S']:6.3f} "
                  f"p12 {p12_e}  {(r['text'] or '')[:60]!r}", flush=True)
    C.write_raw("s0_curve_check", {
        "script": f"experiments/{C.SLUG}/s0_curve_check.py",
        "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
        "september": S.provenance(), "september_run": s_meta, "harness_run": h_meta,
        "readout_ids": READOUT_IDS, "readout_text": "<|end|><|start|>assistant<|channel|>final"
        "<|message|><score>\\n, one forward call", "p12_raws": list(P12_RAWS),
        "seconds": time.time() - t0, "actions": actions}, stamp)


if __name__ == "__main__":
    main()
