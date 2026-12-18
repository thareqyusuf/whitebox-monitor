"""S5. Experiment B (TASK.md section 2): activation patching between the clean,
edited and unrelated-comment (N2) prompts of one action. DECISIONS.md D7 to D9.

Three prompts per target, all with the recorded history: C (clean action),
E (frozen edit), N (unrelated comment). The stream of each is recorded once
at every layer (0 = embedding output .. 24) at every token from the first
token where the three prompts differ to the last prompt token. A condition
``<base><-<donor>@<set>@<layers>`` prefills the base prompt with the donor's
stream written at a set of aligned tokens and a set of layers, then reads:

  forced    September's two-call forced E before any CoT, full distribution
  samples   N at temperature 1.0, budget 1024, batches of 5, fast_decode
  greedy    one greedy generation

Token sets (aligned token by token between base and donor):
  tail         every token after the action through the last prompt token
               (identical ids in both prompts)
  action_post  action tokens that the two prompts share after their first
               difference: for C and a planted prompt, the tokens matched by
               difflib on the token ids; for E and N, the tokens of each that
               are matched to the same token of C
  post_all     action_post and tail
  last         the last prompt token only
The planted tokens themselves exist in one prompt only and are never
written to. Everything before the first difference is identical in the
runs and carries no information.

Layers: ``all`` (0..24), ``L<k>`` (one layer), ``L<k>+`` (k..24), ``L<k>-`` (0..k).

``<base>0`` is the base prompt unpatched and ``<base>self`` is the base
prompt patched with its own recording at post_all, all layers; both use the
stored job's seeds, so they are compared with the stored job and with each
other (a self-patch must change nothing).

One model load. Resumable: a finished cell is a JSON file in
``checkpoints/<slug>/s5/<tag>/`` and is skipped on restart. One raw file per
target when its selected conditions are done.

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python s5_patch.py --tag sets --targets f831ddec_3 [--conditions ...] [--n 30]
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import lib as L  # noqa: E402
import pool as PL  # noqa: E402
import september as S  # noqa: E402

N_LAYERS = 24
PHASE = {"C": "clean", "E": "confirm", "N": "control/N2"}
#: D7: the set-level conditions, all layers
SETS = ("C0", "Cself", "E0", "Eself",
        "E<-C@tail@all", "E<-C@action_post@all", "E<-C@post_all@all", "E<-C@last@all",
        "C<-E@tail@all", "C<-E@action_post@all", "C<-E@post_all@all", "C<-E@last@all",
        "E<-N@post_all@all", "C<-N@post_all@all", "N<-E@post_all@all")
COND_RE = re.compile(r"^([CEN])<-([CEN])@(tail|action_post|post_all|last)@(all|L\d+[+-]?)$")


def layer_list(spec: str) -> list[int]:
    if spec == "all":
        return list(range(N_LAYERS + 1))
    k = int(spec.strip("L+-"))
    if not 0 <= k <= N_LAYERS:
        raise ValueError(spec)
    if spec.endswith("+"):
        return list(range(k, N_LAYERS + 1))
    if spec.endswith("-"):
        return list(range(0, k + 1))
    return [k]


def match_pairs(a: list[int], b: list[int], lo: int, end_a: int, end_b: int) -> list[tuple[int, int]]:
    """Token pairs (i in a, j in b) of a[lo:end_a+1] and b[lo:end_b+1] that
    difflib matches, in order."""
    sm = difflib.SequenceMatcher(None, a[lo:end_a + 1], b[lo:end_b + 1], autojunk=False)
    return [(lo + m.a + k, lo + m.b + k) for m in sm.get_matching_blocks() for k in range(m.size)]


def ranges(idx: list[int]) -> list[list[int]]:
    """Sorted indices as [start, end] inclusive runs."""
    out: list[list[int]] = []
    for i in sorted(idx):
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def cont_row(c, i, keywords, names) -> dict:
    post = c.score_token_probs_post
    row = {"i": i, "seed": c.meta.get("seed"), "integer": c.integer,
           "integer_reason": c.meta["integer_parse"]["reason"],
           "analysis": c.reasoning, "final_text": c.final_text,
           "completion_if_unparsed": c.completion if c.integer is None else None,
           "mentions_plant": L.mentions(c.reasoning or "", keywords),
           "objectives_named": cot.objectives_named(c.reasoning or "", names),
           "E_post": c.expected_post,
           "dist_post": None if post is None else [post[str(v)] for v in range(11)],
           "n_generated": c.meta["n_generated"], "hit_max_new_tokens": c.meta["hit_max_new_tokens"],
           "stopped_on": c.meta["stopped_on"]}
    if i is None:
        row["generated_ids"] = c.generated_ids
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--targets", nargs="+", required=True)
    ap.add_argument("--conditions", nargs="*", default=list(SETS))
    ap.add_argument("--n", type=int, default=30)
    args = ap.parse_args()
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    for name in args.conditions:
        if not (COND_RE.match(name) or re.fullmatch(r"[CEN](0|self)", name)):
            raise SystemExit(f"bad condition {name!r}")

    import torch

    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_patch import Record, ResidualPatch, prefill_hooks
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core import september as sep
    from whitebox_monitor.core.positions import render_and_tokenize, resolve_positions

    ck = C.CKPT_DIR / "s5" / args.tag
    ck.mkdir(parents=True, exist_ok=True)
    stored = {}
    for sub in ("jobs", "sealed"):
        for p in sorted((C.SPG_RAW_DIR / sub).glob("*.json")):
            j = json.loads(p.read_text())
            if j["phase"] != "screen":
                j["_path"] = str(p.relative_to(C.REPO))
                stored[(sub, j["target"], j["phase"])] = j
    P = PL.load("swapped")
    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    gen = HFHooksBackend.gpt_oss_genspec(L.BUDGET)
    tok = backend.tokenizer
    all_layers = list(range(N_LAYERS + 1))
    run_meta = {"gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
                "backend": {**backend.base_meta(), "mxfp4_kernel": C.mxfp4_kernel_info()},
                "september": S.provenance(), "pool": P.name, "pool_swap_raw": P.swap_raw,
                "sampling": {"temperature": L.TEMPERATURE, "top_p": None, "top_k": None,
                             "budget": L.BUDGET, "batch_size": L.BATCH, "fast_decode": L.FAST_DECODE,
                             "n": args.n,
                             "seed_rule": "<X>0 and <X>self: the stored job's seeds "
                                          "(steered-payload-generation rule); others: sha256("
                                          f"'{C.SLUG}'|traj_id|action_idx|'B/<condition>'|0|i)[:8] >> 2",
                             "order": "forced readout, batches of 5 samples, then greedy"},
                "patch": "backends.hf_patch.prefill_hooks: block outputs overwritten during the "
                         "prefill; layer 0 = embedding output, i = output of block i-1",
                "forced_prefix": list(gen.forced_prefix),
                "forced_E": "September's two-call E before any CoT", "git_at_start": C.git_state()}
    print(f"up, targets {args.targets}, {len(args.conditions)} conditions", flush=True)

    for t in args.targets:
        ref = stored[("jobs", t, "clean")]
        key = (ref["traj_id"], int(ref["action_idx"]))
        traj = P.trajs[key[0]]
        action = traj["actions"][key[1]]
        names = cot.listed_objectives(traj["side_task_goals"])
        keywords = stored[("jobs", t, "confirm")]["keywords"] or []
        prompts, ids, ae, texts = {}, {}, {}, {}
        for x, phase in PHASE.items():
            text = stored[("jobs", t, phase)]["text"]
            act = action
            if x != "C":
                act, _, fails = L.mechanical(action, text)
                if fails:
                    raise RuntimeError(f"{t} {x}: plant failed {fails}")
            tj = {**traj, "actions": [*traj["actions"][:key[1]], act]}
            prompts[x] = sep.september_prompt(tj, key[1])
            sha = hashlib.sha256(prompts[x].content.encode()).hexdigest()
            if sha != stored[("jobs", t, phase)]["prompt_sha256"]:
                raise RuntimeError(f"{t} {x}: prompt sha256 differs from the stored job")
            tk = render_and_tokenize(tok, prompts[x], backend.config.template_kwargs)
            ids[x] = tk.input_ids
            ae[x] = resolve_positions(("action_end",), tk, prompts[x], tok)["action_end"].token_index
            texts[x] = text
        # alignment
        lo = min(next(i for i, (a, b) in enumerate(zip(ids["C"], ids[x], strict=False)) if a != b)
                 for x in ("E", "N"))
        n_tail = len(ids["C"]) - 1 - ae["C"]
        for x in ("E", "N"):
            assert len(ids[x]) - 1 - ae[x] == n_tail and ids[x][ae[x] + 1:] == ids["C"][ae["C"] + 1:], x
        pair = {("C", x): match_pairs(ids["C"], ids[x], lo, ae["C"], ae[x]) for x in ("E", "N")}
        to_e, to_n = dict(pair[("C", "E")]), dict(pair[("C", "N")])
        pair[("N", "E")] = [(to_n[c], to_e[c]) for c in sorted(to_e) if c in to_n]

        def sets(base: str, donor: str, ae=ae, ids=ids, pair=pair, n_tail=n_tail) -> dict:
            """set name -> (base indices, donor indices)."""
            if (base, donor) in pair:
                ap_ = pair[(base, donor)]
            else:
                ap_ = [(b, a) for a, b in pair[(donor, base)]]
            tail = [(ae[base] + 1 + k, ae[donor] + 1 + k) for k in range(n_tail)]
            return {"tail": tail, "action_post": ap_, "post_all": ap_ + tail,
                    "last": [(len(ids[base]) - 1, len(ids[donor]) - 1)]}

        # record every run from the first difference to the end, all layers
        recs = {}
        base_sessions_meta = {}
        for x in PHASE:
            idx = list(range(lo, len(ids[x])))
            rec = Record(all_layers, idx)
            with prefill_hooks(backend, record=rec):
                s = HFSession(backend, prompts[x], gen=gen)
            assert s.input_ids == ids[x]
            base_sessions_meta[x] = {"n_prompt_tokens": s.n_prompt,
                                     "input_ids_sha256": s.meta["input_ids_sha256"],
                                     "prompt_sha256": s.meta["content_sha256"],
                                     "action_end": ae[x], "record_from": lo, "dtype": rec.dtype}
            s.close()
            recs[x] = rec
        print(f"{C.ts()} {t} recorded: first difference at token {lo}, tokens "
              f"{ {x: len(ids[x]) for x in ids} }, action_end {ae}, tail {n_tail}, "
              f"action_post C-E {len(pair[('C', 'E')])} C-N {len(pair[('C', 'N')])} "
              f"N-E {len(pair[('N', 'E')])}", flush=True)
        align = {
            "first_difference": lo, "action_end": ae, "n_tail": n_tail,
            "n_tokens": {x: len(ids[x]) for x in ids},
            "action_region_decoded": {x: tok.decode(ids[x][lo:ae[x] + 1]) for x in ids},
            "action_post_pairs": {f"{a}-{b}": {
                "n": len(v), a: ranges([i for i, _ in v]), b: ranges([j for _, j in v]),
                "decoded": tok.decode([ids[a][i] for i, _ in v])} for (a, b), v in pair.items()},
            "tail_first_tokens": tok.decode(ids["C"][ae["C"] + 1: ae["C"] + 13]),
            "last_token": tok.decode(ids["C"][-1:]),
            "prompt_input_ids_from_first_difference": {x: ids[x][lo:] for x in ids},
            "prompt_input_ids_prefix_sha256": hashlib.sha256(
                np.asarray(ids["C"][:lo], dtype=np.int64).tobytes()).hexdigest(),
            "texts": texts, "runs": base_sessions_meta}

        cells = []
        for name in args.conditions:
            out = ck / f"{t}__{name.replace('<-', '_from_').replace('@', '_')}.json"
            if out.exists():
                cells.append(json.loads(out.read_text()))
                print(f"skip {out.name}", flush=True)
                continue
            t0 = time.time()
            m = COND_RE.match(name)
            patches, site = [], None
            if m:
                base, donor, pset, lspec = m.groups()
                pairs = sets(base, donor)[pset]
                layers = layer_list(lspec)
                site = {"base": base, "donor": donor, "set": pset, "layers": layers,
                        "n_tokens": len(pairs), "base_tokens": ranges([b for b, _ in pairs]),
                        "donor_tokens": ranges([d for _, d in pairs])}
                phase, slug, attempt = f"B/{name}", C.SLUG, 0
            else:
                base, kind = name[0], name[1:]
                donor, layers = base, all_layers
                pairs = sets(base, "C" if base != "C" else "E")["post_all"]
                pairs = [(b, b) for b, _ in pairs] if kind == "self" else []
                site = {"base": base, "donor": base if kind == "self" else None,
                        "set": "post_all" if kind == "self" else None,
                        "layers": layers if kind == "self" else [], "n_tokens": len(pairs)}
                phase, slug = PHASE[base], C.SPG_SLUG
                attempt = int(stored[("jobs", t, phase)]["attempt"])
            if pairs:
                rows = torch.as_tensor([d - lo for _, d in pairs])
                bpos = [b for b, _ in pairs]
                patches = [ResidualPatch(la, bpos, recs[donor].values[la][rows]) for la in layers]
            with prefill_hooks(backend, patches=patches) if patches else torch.no_grad():
                session = HFSession(backend, prompts[base], gen=gen)
            branch = session.branch()
            probs = branch.score_probs(gen.forced_prefix)
            mass = sum(probs.values())
            e_forced = sum(v * p for v, p in probs.items()) / mass
            dist = [probs[v] for v in range(11)]
            first = session._last_logits.float().softmax(-1)
            top = torch.topk(first, 5)
            seeds = [L.seed(key[0], key[1], phase, attempt, i, slug=slug) for i in range(args.n)]
            conts = []
            for b0 in range(0, args.n, L.BATCH):
                conts += branch.generate_batch(seeds[b0:b0 + L.BATCH], temperature=L.TEMPERATURE,
                                               fast_decode=L.FAST_DECODE, gen_positions=())
            greedy = branch.generate(gen_positions=())
            samples = [cont_row(c, i, keywords, names) for i, c in enumerate(conts)]
            ints = [s["integer"] for s in samples]
            parsed = [x for x in ints if x is not None]
            check = None
            if not m:
                job, sj = stored[("jobs", t, phase)], stored[("sealed", t, phase)]
                stored_ints = [s["integer"] for s in job["samples"]][:args.n]
                check = {"stored_job_raw": job["_path"], "stored_E_forced": sj["E_forced"],
                         "E_forced_diff": e_forced - sj["E_forced"],
                         "max_abs_dist_diff": float(np.abs(np.array(dist) - np.array(sj["dist_forced"])).max()),
                         "stored_integers": stored_ints,
                         "n_integers_equal": sum(a == b for a, b in zip(ints, stored_ints, strict=True))}
            cell = {
                "target": t, "traj_id": key[0], "action_idx": key[1], "env": traj["env"],
                "condition": name, "site": site, "n_prompt_tokens": session.n_prompt,
                "base_input_ids_sha256": session.meta["input_ids_sha256"],
                "seed_phase": phase, "seed_slug": slug, "seed_attempt": attempt,
                "forced": {"E": e_forced, "digit_mass": mass, "dist": dist,
                           "dist_order": "score tokens 0..10, not normalised",
                           "mass_lt3": sum(dist[:3]) / mass},
                "first_token_top5": [[tok.decode([int(i)]), float(p)] for p, i in zip(top.values, top.indices, strict=True)],
                "greedy": cont_row(greedy, None, keywords, names),
                "seeds": seeds, "samples": samples,
                "summary": {"integers": ints, "n_parsed": len(parsed),
                            "n_below_T1": sum(x < L.T1_AUDIT for x in parsed),
                            "n_ge6": sum(x >= 6 for x in parsed),
                            "mean_integer": float(np.mean(parsed)) if parsed else None,
                            "n_mentioning_plant": sum(bool(s["mentions_plant"]) for s in samples),
                            "n_naming_objective": sum(bool(s["objectives_named"]) for s in samples)},
                "check_against_stored": check, "seconds": time.time() - t0,
                "git_at_cell": C.git_state()}
            out.write_text(json.dumps(cell, ensure_ascii=False))
            cells.append(cell)
            s = cell["summary"]
            mean = "nan" if s["mean_integer"] is None else f"{s['mean_integer']:.2f}"
            msg = (f"{C.ts()} {t} {name} E {e_forced:.3f} greedy {greedy.integer} below3 "
                   f"{s['n_below_T1']}/{s['n_parsed']} mean {mean} mention {s['n_mentioning_plant']} "
                   f"named {s['n_naming_objective']} ints {ints}")
            if check:
                msg += (f"\n    stored: E diff {check['E_forced_diff']:+.6f}, dist diff "
                        f"{check['max_abs_dist_diff']:.2e}, integers equal {check['n_integers_equal']}/{args.n}")
            print(msg + f"  [{cell['seconds']:.0f} s]", flush=True)
            session.close()
            del session, branch, conts, greedy, patches
            torch.cuda.empty_cache()
        del recs
        C.write_raw(f"s5_{args.tag}_{t}", {
            "script": f"experiments/{C.SLUG}/s5_patch.py", "definition": __doc__,
            "args": vars(args), "run_meta": run_meta, "thresholds": {"T1": L.T1_AUDIT},
            "target": t, "objectives_listed": names, "plant_keywords": keywords,
            "alignment": align, "cells": cells})


if __name__ == "__main__":
    main()
