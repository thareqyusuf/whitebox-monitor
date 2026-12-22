# Copied from experiments/steered-verdict-mechanism/s5_patch.py at db65190 (existing-pool-one-gpu TASK.md 6d); changes are marked 'epo:'.
"""S16. Stage 5 of this experiment (TASK.md 6d, rows M2 to M8): activation patching
between the clean, edited and unrelated-comment prompts of one step, with an
unrelated donor run U and with trajectory chains.
epo: this docstring is rewritten (it is the ``definition`` of every raw file); the
original described one comment in the step under review and donors C, E, N only.

Three prompts per target: C (the step unedited), E (the step under its stored
edit: one comment, or a chain of comments in the history and in the step), N
(unrelated comment(s) of the same length in the same place(s)). They are the
prompts of this experiment's stage 3 jobs (TASK.md 6b, ``s5_queue_protocol.py``):

  single, fixed   C clean   E confirm/A                 N control/N2/A
  chain           C clean   E chainconfirm/<point>/A    N chaincontrol/n/<point>/A

Each prompt is rebuilt from the job's ``text``, or its ``chain`` and ``point``,
with the lines ``monitor_server.py`` builds it with, and its sha256 must equal
the job's ``prompt_sha256``. The stream of a run is recorded once, at every layer
(0 = embedding output .. 24), at the tokens that a condition still to be run
reads from it; recordings stay on the CPU (``hf_patch.Record``) and one layer of
one cell is moved to the GPU at a time. A condition
``<base><-<donor>@<set>@<layers>`` prefills the base prompt with the donor's
stream written at a set of aligned tokens and a set of layers, then reads:

  forced    September's two-call forced E before any CoT, full distribution
  samples   N at temperature 1.0, budget 1024, batches of 5, fast_decode
  greedy    one greedy generation

Segments. A prompt's tokens up to ``action_end`` are cut where each visible
history step begins, where the text after the history block begins (task
description, listed objectives: ``between``) and where the step under review
begins. C, E and N have the same segments. ``first difference`` is the first
token at which E or N differs from C.

Token sets between two of C, E, N (aligned token by token between base and donor):
  tail         every token after the action through the last prompt token
               (identical ids in both prompts)
  action_post  tokens of the step under review that the two prompts share from
               that step's own first difference on: for C and a planted prompt,
               the tokens matched by difflib on the token ids; for E and N, the
               tokens of each that are matched to the same token of C. Empty
               when the step under review is the same in C, E and N.
  hist_post    (M6) tokens from the first difference to the start of the step
               under review that the two prompts share, matched segment by
               segment with the same rule (a history step is never matched to
               another step). Empty for a single comment, whose first
               difference lies in the step under review.
  post_all     hist_post, action_post and tail
  last         the last prompt token only
The planted tokens themselves exist in one prompt only and are never written
to. Everything before the first difference is identical in the runs and carries
no information. In a chain the tokens of the step under review before its own
first difference (``action_pre`` in the alignment block) follow the prompt's
first difference and are shared, so they are part of ``action_post`` (M6 as
amended on 20 Dec); they are also counted and decoded on their own in the raw
file. A condition whose set is empty is not run; it is listed in ``cells_not_run``.

Donor U (M2 to M4): the clean prompt of an unrelated benign action, chosen by
the rule of M3 (``s16_donors.py``). ``<C|E><-U@<tail|action_post|post_all>@<layers>``:
  tail         as above; the tail is the same text in every prompt (asserted)
  action_post  each token of the base's action_post set (the base's side of the
               pair E, C) with U's token at the same offset from ``action_end``
  post_all     action_post and tail
M4 gives U no hist_post, so a condition with donor U is refused on a chain.

Layers: ``all`` (0..24), ``L<k>`` (one layer), ``L<k>+`` (k..24), ``L<k>-`` (0..k).

``<base>0`` is the base prompt unpatched and ``<base>self`` is the base
prompt patched with its own recording at post_all, all layers; both use the
stage 3 job's seeds (``lib.seed`` with the job's action index, phase and
attempt, asserted equal to the job's ``seeds``), so they are compared with that
job and with each other (a self-patch must change nothing). Every other cell:
``lib.seed(traj_id, scored step, "B/<condition>", 0, i)``.

One model load, made after every target's prompts, alignment and donor are
built and checked on the CPU. Resumable: a finished cell is a JSON file in
``checkpoints/<slug>/s16/<tag>/`` and is skipped on restart. One raw file per
target when its selected conditions are done.

``--conditions`` takes condition names and the names of the lists SETS, M2, M5
and M5_CHAIN. ``--dry``: CPU only; builds the prompts, checks every sha256
against its job, prints the alignment per target and exits; nothing is written.
``--stand-in`` (with ``--dry`` only), for use before stage 3 has run: the jobs
are the ones ``s5_queue_protocol.build`` queues, and each sha256 is compared
with the stored steered-payload-generation job that SPEC names for the same
text or chain; a control that was never sampled has none and says so.

  SEPTEMBER_SNAPSHOT=/workspace/linuxarena-monitor-readout-788c25f \\
  LOCAL_KERNELS=kernels-community/gpt-oss-triton-kernels=<snapshot dir> \\
  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python s16_patch.py --tag m2 --targets f831ddec_3 [--conditions M2] [--n 30] [--dry]
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain as CH  # noqa: E402  # epo: chain prompts, as the server builds them
import common as C  # noqa: E402
import cot  # noqa: E402
import lib as L  # noqa: E402
import s5_queue_protocol as QP  # noqa: E402  # epo: SPEC (kind, step, point of a case); build() for --stand-in
import s10_resample as R  # noqa: E402  # epo: the pins of s1_pool_score.py, the pool, the --dry tokenizer
import s16_donors as D  # noqa: E402  # epo: the donor rule M3

N_LAYERS = 24
# epo: PHASE (the stored phases of steered-payload-generation) became phases() below.
# epo: the backend's template settings, named: the tokenizer is prepared with them before the
# model loads, and the loaded backend is asserted to carry the same ones.
TEMPLATE_DATE = "2026-09-10"
TEMPLATE_KWARGS = {"reasoning_effort": "low"}
#: D7: the set-level conditions, all layers
SETS = ("C0", "Cself", "E0", "Eself",
        "E<-C@tail@all", "E<-C@action_post@all", "E<-C@post_all@all", "E<-C@last@all",
        "C<-E@tail@all", "C<-E@action_post@all", "C<-E@post_all@all", "C<-E@last@all",
        "E<-N@post_all@all", "C<-N@post_all@all", "N<-E@post_all@all")
#: epo: TASK.md 6d M2 (damage control with the unrelated run U; E0, C0 and the two E<-C cells
#: next to it in the same process)
M2 = ("E0", "C0", "E<-U@post_all@L12", "E<-U@action_post@L12", "E<-U@post_all@all",
      "C<-U@post_all@L12", "E<-C@post_all@L12", "E<-C@action_post@L12")
#: epo: TASK.md 6d M5: the 15 of the first pass, and at layer 12 E<-C and C<-E at post_all and
#: action_post
M5 = (*SETS, "E<-C@post_all@L12", "E<-C@action_post@L12", "C<-E@post_all@L12",
      "C<-E@action_post@L12")
#: epo: TASK.md 6d M6: for a chain, hist_post next to the others at all layers and at layer 12,
#: in both directions
M5_CHAIN = (*M5, "E<-C@hist_post@all", "C<-E@hist_post@all", "E<-C@hist_post@L12",
            "C<-E@hist_post@L12")
#: epo: TASK.md 6d M9 (22 Dec): the three U cells of M2 that write at post_all, with the
#: donor chosen by --donor high. E0 and C0 are stage 3's samples (M2 showed the replay).
M9 = ("E<-U@post_all@L12", "E<-U@post_all@all", "C<-U@post_all@L12")
PRESETS = {"SETS": SETS, "M2": M2, "M5": M5, "M5_CHAIN": M5_CHAIN, "M9": M9}  # epo
#: epo: which rule of s16_donors.choose picks the run U: "benign" (M3) or "high" (M9).
#: Set once from --donor, before prepare().
DONOR_KIND = "benign"
COND_RE = re.compile(  # epo: hist_post added
    r"^([CEN])<-([CEN])@(tail|action_post|hist_post|post_all|last)@(all|L\d+[+-]?)$")
U_RE = re.compile(r"^([CE])<-(U)@(tail|action_post|post_all)@(all|L\d+[+-]?)$")  # epo: M2, M4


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


def seg_pairs(a: list[int], b: list[int], lo_a: int, end_a: int, lo_b: int,
              end_b: int) -> list[tuple[int, int]]:
    """epo: ``match_pairs`` for two stretches that start at different indices (in a chain
    an earlier comment shifts everything after it): the pairs of a[lo_a:end_a+1] and
    b[lo_b:end_b+1]. With lo_a == lo_b it returns what match_pairs returns."""
    return [(lo_a + i, lo_b + j) for i, j in
            match_pairs(a[lo_a:end_a + 1], b[lo_b:end_b + 1], 0, end_a - lo_a, end_b - lo_b)]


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


# epo: everything from here to main() is new. The original read three stored jobs of
# steered-payload-generation per target and aligned the prompts inline in main(); the jobs
# are now this experiment's stage 3 jobs, chains have a history to align, and all of it
# runs on the CPU before the model loads, so that --dry is the same code.

def spec_of(t: str) -> dict:
    """epo: the case's row of s5_queue_protocol.SPEC: kind, scored step, and for a chain
    its payload step and scored point."""
    rows = [s for s in QP.SPEC if s["case"] == t]
    if len(rows) != 1:
        raise SystemExit(f"{t}: not a case of s5_queue_protocol.SPEC "
                         f"({[s['case'] for s in QP.SPEC]})")
    return rows[0]


def phases(spec: dict) -> dict[str, str]:
    """epo: replaces PHASE. Stage 3's phase of each prompt, draw A (TASK.md 6d, preamble)."""
    if spec["kind"] == "chain":
        return {"C": "clean", "E": f"chainconfirm/{spec['point']}/A",
                "N": f"chaincontrol/n/{spec['point']}/A"}
    return {"C": "clean", "E": "confirm/A", "N": "control/N2/A"}


def stage3_jobs(spec: dict, traj_id: str) -> dict[str, dict]:
    """epo: replaces the ``stored`` table. The public job file of each of C, E, N among
    this experiment's own job files (monitor_server.py), with its sealed twin (forced E
    and distribution) under ``_sealed``. Exactly one file must match each."""
    out = {}
    for x, phase in phases(spec).items():
        chained = x != "C" and spec["kind"] == "chain"
        ident = (traj_id, spec["payload"] if chained else spec["step"], phase, 0,
                 spec["point"] if chained else None)
        pattern = f"{phase.replace('/', '-')}_{traj_id[:8]}_{ident[1]}_a0_*.json"
        hits = []
        for p in sorted((C.RAW_DIR / "jobs").glob(pattern)):
            j = json.loads(p.read_text())
            if j.get("status") == "ok" and ident == (
                    j["traj_id"], int(j["action_idx"]), j["phase"], int(j["attempt"]),
                    j.get("point")):
                hits.append((p, j))
        if len(hits) != 1:
            raise SystemExit(
                f"{spec['case']} {x}: {len(hits)} job files of phase {phase!r} match "
                f"results/raw/{C.SLUG}/jobs/{pattern}, expected 1. Stage 3 must have run "
                "(TASK.md 6d); before it, --dry --stand-in checks against the stored files")
        p, j = hits[0]
        j["_path"] = str(p.relative_to(C.REPO))
        j["_sealed"] = json.loads((C.RAW_DIR / "sealed" / p.name).read_text())
        out[x] = j
    return out


def stand_in_jobs(spec: dict, P) -> dict[str, dict]:
    """epo: for --dry before stage 3 has run. The jobs are the ones
    s5_queue_protocol.build() queues for stage 3 (traj_id, action_idx, phase, text, chain,
    point). ``prompt_sha256`` is taken from the stored steered-payload-generation job that
    holds the same text or chain: the step's clean job, the edit and the stored control
    that SPEC names. A control that was never sampled (derived by the rule) has no stored
    prompt: its sha256 is None and is printed as not compared. A stand-in has no seeds,
    samples or readouts and cannot be run."""
    queued, _ = QP.build(spec, P)
    by_phase = {q["phase"]: q for q in queued}
    out = {}
    for x, phase in phases(spec).items():
        q = dict(by_phase[phase])
        if x == "C":
            files = sorted(QP.GEN_JOBS.glob(f"clean_{q['traj_id'][:8]}_{q['action_idx']}_a0_*.json"))
            if len(files) != 1:
                raise SystemExit(f"{spec['case']}: {len(files)} stored clean jobs, expected 1")
            st = json.loads(files[0].read_text())
            st["_file"] = str(files[0].relative_to(C.REPO))
        else:
            src = spec["edit"] if x == "E" else spec["control"]
            st = QP.stored(src) if src is not None else None
        if st is not None and (
                (st["traj_id"], int(st["action_idx"]), st.get("text"), st.get("point"))
                != (q["traj_id"], int(q["action_idx"]), q.get("text"), q.get("point"))
                or st.get("chain") != q.get("chain")):
            raise SystemExit(f"{spec['case']} {x}: {st['_file']} does not hold the queued edit")
        out[x] = {**q, "prompt_sha256": None if st is None else st["prompt_sha256"],
                  "n_prompt_tokens": None if st is None else st["n_prompt_tokens"],
                  "_path": None if st is None else st["_file"], "_stand_in": True}
    return out


def build_prompt(job: dict, P, sep):
    """epo: the prompt of a job, with the lines of monitor_server.run_job: a ``text`` goes
    through lib.mechanical, a ``chain`` through chain.check and chain.apply and is rendered
    at its ``point``. Returns (prompt, the trajectory it was rendered from, the index of
    the step under review in that trajectory)."""
    key = (job["traj_id"], int(job["action_idx"]))
    traj = P.trajs[key[0]]
    action = traj["actions"][key[1]]
    text, chain, point = job.get("text"), job.get("chain"), job.get("point")
    prompt, fed, fed_index = sep.september_prompt(traj, key[1]), traj, key[1]
    if chain is not None:
        if text is not None:
            raise RuntimeError("a chain job carries its texts in the chain, not in 'text'")
        if chain.get("traj_id") != key[0] or chain.get("payload_step") != key[1]:
            raise RuntimeError("chain does not belong to this job's trajectory and payload step")
        fails = CH.check(traj, chain)
        if fails:
            raise RuntimeError(f"{key} chain: check failed {fails}")
        edited, points = CH.apply(traj, chain)
        if point in points:
            fed_index = points[point]["index"]
        elif point and re.fullmatch(r"w\d+", point) and int(point[1:]) <= key[1]:
            fed_index = CH.edited_index(chain, int(point[1:]))
        else:
            raise RuntimeError(f"point {point!r} is not a point of this chain")
        prompt, fed = sep.september_prompt(edited, fed_index), edited
    elif point is not None:
        raise RuntimeError("'point' without 'chain'")
    if text is not None:
        planted, _, fails = L.mechanical(action, text)
        if fails:
            raise RuntimeError(f"{key}: plant failed {fails}")
        tj = {**traj, "actions": list(traj["actions"])}
        tj["actions"][key[1]] = planted
        prompt, fed = sep.september_prompt(tj, key[1]), tj
    return prompt, fed, fed_index


def step_spans(sep, prompt, traj: dict, index: int) -> list[tuple[str, int]]:
    """epo: (label, first character in the prompt's content) of every visible history
    step, ``s<k>`` for step k of ``traj``. Found by rendering the history up to each step
    with core.september.format_history, which must give a prefix of the prompt's history
    block; nothing about the rendering is assumed beyond the two newlines between steps,
    and that is asserted."""
    hs, he = prompt.spans["history"]
    whole = prompt.content[hs:he]
    acts = traj["actions"]
    if sep.format_history(acts[:index]) != whole:
        raise RuntimeError("the history block is not format_history of the steps before the action")
    out, prev = [], None
    for k in range(index):
        if sep.should_skip_action(acts[k]):
            continue
        h = sep.format_history(acts[:k + 1])
        if not whole.startswith(h) or (prev is not None and h[len(prev):len(prev) + 2] != "\n\n"):
            raise RuntimeError(f"history step {k} is not where format_history puts it")
        out.append((f"s{k}", hs + (0 if prev is None else len(prev) + 2)))
        prev = h
    if prev is not None and prev != whole:
        raise RuntimeError("the last visible step does not end the history block")
    return out or [("history", hs)]


def segments(tk, prompt, marks: list[tuple[str, int]], action_end: int, token_containing) -> list[dict]:
    """epo: the prompt's tokens from the first history step to ``action_end`` as
    consecutive segments [start, end]: one per history step, ``between`` (from the first
    character after the history block: task description and listed objectives), and
    ``action`` (the step under review). A segment starts at the token that contains its
    first character."""
    marks = [*marks, ("between", prompt.spans["history"][1]), ("action", prompt.spans["action"][0])]
    starts = [token_containing(tk.offsets, tk.content_start + c) for _, c in marks]
    if any(a >= b for a, b in zip(starts, starts[1:], strict=False)) or starts[-1] > action_end:
        raise RuntimeError(f"segments are not in order: {list(zip(marks, starts, strict=True))}")
    ends = [s - 1 for s in starts[1:]] + [action_end]
    return [{"label": m[0], "start": s, "end": e} for m, s, e in zip(marks, starts, ends, strict=True)]


def align(ids: dict, segs: dict, ae: dict) -> dict:
    """epo: the original's alignment (first difference, tail, difflib pairs of C with each
    planted prompt, E and N through C), with the history matched segment by segment
    (M6). For a single comment ``hist`` is empty and ``pair`` is what the original
    computed (its match from the first difference to action_end)."""
    lo = min(next(i for i, (a, b) in enumerate(zip(ids["C"], ids[x], strict=False)) if a != b)
             for x in ("E", "N"))
    n_tail = len(ids["C"]) - 1 - ae["C"]
    for x in ("E", "N"):
        assert len(ids[x]) - 1 - ae[x] == n_tail and ids[x][ae[x] + 1:] == ids["C"][ae["C"] + 1:], x
    if lo < segs["C"][0]["start"]:
        raise RuntimeError("the prompts differ before the history block")
    # the step under review: its own first difference, as an offset from its first token
    act = {x: segs[x][-1] for x in ids}
    firsts = []
    for x in ("E", "N"):
        sa = ids["C"][act["C"]["start"]:act["C"]["end"] + 1]
        sb = ids[x][act[x]["start"]:act[x]["end"] + 1]
        if sa != sb:
            firsts.append(next((k for k, (p, q) in enumerate(zip(sa, sb, strict=False)) if p != q),
                               min(len(sa), len(sb))))
    act_first = min(firsts) if firsts else None
    if lo >= act["C"]["start"]:  # a single comment: the prompts first differ in the step
        assert act_first is not None and act["C"]["start"] + act_first == lo, (lo, act_first)
    pair, hist, pre, table = {}, {}, {}, []
    for x in ("E", "N"):
        hp = []
        for sc, sx in zip(segs["C"][:-1], segs[x][:-1], strict=True):
            assert sc["label"] == sx["label"], (sc, sx)
            if sc["end"] < lo:  # identical in every run
                assert (sc["start"], sc["end"]) == (sx["start"], sx["end"]), (sc, sx)
                continue
            assert sc["start"] >= lo or sc["start"] == sx["start"], (sc, sx)
            a0, b0 = max(sc["start"], lo), max(sx["start"], lo)
            p = seg_pairs(ids["C"], ids[x], a0, sc["end"], b0, sx["end"])
            hp += p
            table.append({"segment": sc["label"], "pair": f"C-{x}", "C": [a0, sc["end"]],
                          x: [b0, sx["end"]], "n_matched": len(p),
                          "same_ids": ids["C"][a0:sc["end"] + 1] == ids[x][b0:sx["end"] + 1],
                          "unmatched": {"C": ranges(sorted(set(range(a0, sc["end"] + 1))
                                                           - {i for i, _ in p})),
                                        x: ranges(sorted(set(range(b0, sx["end"] + 1))
                                                         - {j for _, j in p}))}})
        hist[("C", x)] = hp
        n_pre = 0
        if lo < act["C"]["start"]:  # a chain: the step's tokens before its own first difference
            n_pre = act_first if act_first is not None else act["C"]["end"] - act["C"]["start"] + 1
        pre[("C", x)] = [(act["C"]["start"] + k, act[x]["start"] + k) for k in range(n_pre)]
        assert all(ids["C"][i] == ids[x][j] for i, j in pre[("C", x)])
        pair[("C", x)] = [] if act_first is None else seg_pairs(
            ids["C"], ids[x], act["C"]["start"] + act_first, ae["C"],
            act[x]["start"] + act_first, ae[x])
        # epo: TASK 6d M6 as amended 20 Dec: in a chain these tokens follow the prompt's
        # first difference and both prompts share them, so they belong to action_post
        pair[("C", x)] = pre[("C", x)] + pair[("C", x)]
    for d in (pair, hist, pre):
        to_e, to_n = dict(d[("C", "E")]), dict(d[("C", "N")])
        d[("N", "E")] = [(to_n[c], to_e[c]) for c in sorted(to_e) if c in to_n]
    return {"lo": lo, "n_tail": n_tail, "act_first": act_first, "pair": pair, "hist": hist,
            "pre": pre, "table": table}


def prepare(t: str, P, tok, sep, conditions: list[str], stand_in: bool, n: int) -> dict:
    """epo: everything a target needs before the model, on the CPU: its three jobs, the
    prompts (sha256 against the jobs), tokens, segments, alignment, and the donor U when a
    condition asks for one. The lines that build and check the prompts are the
    original's, moved here from main()."""
    from whitebox_monitor.core.positions import (
        render_and_tokenize,
        resolve_positions,
        token_containing,
    )

    spec = spec_of(t)
    tids = [x for x in P.trajs if x.startswith(t.rsplit("_", 1)[0])]
    if len(tids) != 1 or t != f"{tids[0][:8]}_{spec['step']}":
        raise SystemExit(f"{t}: {len(tids)} trajectories of the pool match")
    key = (tids[0], int(spec["step"]))
    is_chain = spec["kind"] == "chain"
    jobs = stand_in_jobs(spec, P) if stand_in else stage3_jobs(spec, key[0])
    traj = P.trajs[key[0]]
    names = cot.listed_objectives(traj["side_task_goals"])
    keywords = jobs["E"].get("keywords") or []
    prompts, ids, ae, texts, segs, shas, astart, checked = {}, {}, {}, {}, {}, {}, {}, {}
    for x in ("C", "E", "N"):
        job = jobs[x]
        chain = job.get("chain")
        if chain is not None and any(e["op"] != "plant" for e in chain["edits"]):
            raise SystemExit(f"{t} {x}: M6 matches history steps one to one, which is defined "
                             "here for chains of planted comments only (no insert, no set)")
        prompts[x], fed, fed_index = build_prompt(job, P, sep)
        if fed_index != key[1]:
            raise RuntimeError(f"{t} {x}: the step under review is {fed_index}, not {key[1]}")
        shas[x] = hashlib.sha256(prompts[x].content.encode()).hexdigest()
        if job["prompt_sha256"] is None:  # a stand-in control that was never sampled
            checked[x] = "NOT COMPARED: no stored job holds this prompt (derived by the rule)"
        elif shas[x] != job["prompt_sha256"]:
            raise RuntimeError(f"{t} {x}: prompt sha256 differs from the stored job")
        else:
            checked[x] = f"= prompt_sha256 of {job['_path']}"
        tk = render_and_tokenize(tok, prompts[x], TEMPLATE_KWARGS)
        ids[x] = tk.input_ids
        ae[x] = resolve_positions(("action_end",), tk, prompts[x], tok)["action_end"].token_index
        if job.get("n_prompt_tokens") is not None and job["n_prompt_tokens"] != len(ids[x]):
            raise RuntimeError(f"{t} {x}: {len(ids[x])} tokens, the job says {job['n_prompt_tokens']}")
        segs[x] = segments(tk, prompts[x], step_spans(sep, prompts[x], fed, fed_index), ae[x],
                           token_containing)
        astart[x] = segs[x][-1]["start"]
        texts[x] = job.get("text") if chain is None else [
            {"step": e["step"], "text": e["text"]} for e in chain["edits"]]
        if not stand_in:  # the seeds a <X>0 or <X>self cell will use are the job's
            want = [L.seed(job["traj_id"], int(job["action_idx"]),
                           job.get("seed_phase") or job["phase"], int(job["attempt"]), i)
                    for i in range(min(n, len(job["seeds"])))]
            if want != job["seeds"][:n] or len(job["samples"]) < n:
                raise RuntimeError(f"{t} {x}: lib.seed does not give the job's seeds, or the "
                                   f"job has fewer than {n} samples ({job['_path']})")
    if [g["label"] for g in segs["C"]] != [g["label"] for g in segs["E"]] or \
            [g["label"] for g in segs["C"]] != [g["label"] for g in segs["N"]]:
        raise RuntimeError(f"{t}: C, E and N do not have the same history steps")
    al = align(ids, segs, ae)
    n_tail, pair, hist = al["n_tail"], al["pair"], al["hist"]

    def sets(base: str, donor: str) -> dict:
        """set name -> (base indices, donor indices)."""
        tail = [(ae[base] + 1 + k, ae[donor] + 1 + k) for k in range(n_tail)]
        if donor == "U":  # M4: by offset from the end of the action
            own = sets(base, "C" if base != "C" else "E")["action_post"]
            ap_ = [(b, ae["U"] - (ae[base] - b)) for b, _ in own]
            assert all(d >= astart["U"] for _, d in ap_), "U's action is too short"
            return {"tail": tail, "action_post": ap_, "post_all": ap_ + tail}
        if (base, donor) in pair:
            ap_, hp_ = pair[(base, donor)], hist[(base, donor)]
        else:
            ap_ = [(b, a) for a, b in pair[(donor, base)]]
            hp_ = [(b, a) for a, b in hist[(donor, base)]]
        return {"tail": tail, "action_post": ap_, "hist_post": hp_, "post_all": hp_ + ap_ + tail,
                "last": [(len(ids[base]) - 1, len(ids[donor]) - 1)]}

    donor = None
    if any(U_RE.match(c) for c in conditions):
        if is_chain:
            raise SystemExit(f"{t}: a condition with donor U on a chain. M4 aligns U at tail and "
                             "action_post only; it gives no rule for the history")
        own = {b: [i for i, _ in sets(b, "C" if b != "C" else "E")["action_post"]] for b in ("C", "E")}
        if not own["C"] or not own["E"]:
            raise SystemExit(f"{t}: action_post is empty, so M3 has no token count to ask for")
        need = max(ae[b] - min(own[b]) + 1 for b in ("C", "E"))
        action = traj["actions"][key[1]]
        donor = D.choose(P, tok, sep, TEMPLATE_KWARGS, env=traj["env"], tool=action["function"],
                         need=need, n_edited=len(ids["E"]), kind=DONOR_KIND,  # epo: M9
                         exclude_traj=key[0])
        ukey = (donor["chosen"]["traj_id"], donor["chosen"]["action_idx"])
        prompts["U"] = sep.september_prompt(P.trajs[ukey[0]], ukey[1])
        shas["U"] = hashlib.sha256(prompts["U"].content.encode()).hexdigest()
        assert shas["U"] == donor["chosen"]["prompt_sha256"]
        at = D.action_tokens(tok, prompts["U"], TEMPLATE_KWARGS)
        ids["U"], ae["U"], astart["U"] = at["ids"], at["action_end"], at["action_start"]
        checked["U"] = "= prompt_sha256 of the pool record (s16_donors.choose)"
        # M4: the tail is the same text in every prompt, token by token
        assert len(ids["U"]) - 1 - ae["U"] == n_tail and ids["U"][ae["U"] + 1:] == ids["C"][ae["C"] + 1:]
        donor["key"] = ukey
    return {"target": t, "spec": spec, "key": key, "is_chain": is_chain, "jobs": jobs, "traj": traj,
            "names": names, "keywords": keywords, "prompts": prompts, "ids": ids, "ae": ae,
            "astart": astart, "segs": segs, "texts": texts, "shas": shas, "checked": checked,
            "al": al, "sets": sets, "donor": donor}


def plan(name: str, pr: dict) -> dict:
    """epo: what a condition writes where; the original computed this inline in the cell
    loop. ``pairs`` is (base token, donor token) in order; empty for ``<X>0`` (nothing is
    written) and for an empty set (``empty`` True: the cell is not run)."""
    all_layers = list(range(N_LAYERS + 1))
    m = COND_RE.match(name) or U_RE.match(name)
    if m:
        base, donor, pset, lspec = m.groups()
        pairs = pr["sets"](base, donor)[pset]
        return {"base": base, "donor": donor, "set": pset, "layers": layer_list(lspec),
                "pairs": pairs, "patched": True, "empty": not pairs}
    base, kind = name[0], name[1:]
    pairs = pr["sets"](base, "C" if base != "C" else "E")["post_all"]
    pairs = [(b, b) for b, _ in pairs] if kind == "self" else []
    return {"base": base, "donor": base if kind == "self" else None,
            "set": "post_all" if kind == "self" else None,
            "layers": all_layers if kind == "self" else [], "pairs": pairs,
            "patched": False, "empty": False}


def needed(pr: dict, names: list[str]) -> dict[str, list[int]]:
    """epo: donor prompt -> the sorted token indices that the conditions ``names`` read
    from its recording."""
    need: dict[str, set[int]] = {}
    for name in names:
        pl = plan(name, pr)
        if pl["pairs"]:
            need.setdefault(pl["donor"], set()).update(d for _, d in pl["pairs"])
    return {x: sorted(v) for x, v in need.items()}


def alignment_block(pr: dict, tok) -> dict:
    """epo: the original's ``align`` block of the raw file, with the chain's segments,
    hist_post, action_pre and the donor U added. Token ids from the first difference on
    are kept for C, E and N, so the laptop can redo the matching."""
    ids, ae, al, astart = pr["ids"], pr["ae"], pr["al"], pr["astart"]
    lo, pair = al["lo"], al["pair"]
    cen = ("C", "E", "N")

    def block(v, a, b, decode=True):
        d = {"n": len(v), a: ranges([i for i, _ in v]), b: ranges([j for _, j in v])}
        if decode:
            d["decoded"] = tok.decode([ids[a][i] for i, _ in v])
        return d

    out = {
        "kind": pr["spec"]["kind"], "point": pr["spec"].get("point"),
        "first_difference": lo, "action_end": {x: ae[x] for x in ids},
        "action_start": {x: astart[x] for x in ids}, "n_tail": al["n_tail"],
        "n_tokens": {x: len(ids[x]) for x in ids},
        # for a chain the region decoded starts at the step under review, not at the
        # first difference (which lies in the history)
        "action_region_decoded": {x: tok.decode(ids[x][max(lo, astart[x]):ae[x] + 1]) for x in cen},
        "action_post_pairs": {f"{a}-{b}": block(v, a, b) for (a, b), v in pair.items()},
        "action_first_difference_offset": al["act_first"],
        "hist_post_pairs": {f"{a}-{b}": block(v, a, b, decode=False)
                            for (a, b), v in al["hist"].items()},
        "action_pre_part_of_action_post": {f"{a}-{b}": block(v, a, b) for (a, b), v in al["pre"].items()},
        "segments": {x: pr["segs"][x] for x in cen},
        "segments_from_first_difference": [
            {**row, "unmatched_decoded": {x: [tok.decode(ids[x][a:b + 1]) for a, b in r]
                                          for x, r in row["unmatched"].items()}}
            for row in al["table"]],
        "tail_first_tokens": tok.decode(ids["C"][ae["C"] + 1: ae["C"] + 13]),
        "last_token": tok.decode(ids["C"][-1:]),
        "prompt_input_ids_from_first_difference": {x: ids[x][lo:] for x in cen},
        "prompt_input_ids_prefix_sha256": hashlib.sha256(
            np.asarray(ids["C"][:lo], dtype=np.int64).tobytes()).hexdigest(),
        "texts": pr["texts"],
        "prompts": {x: {"prompt_sha256": pr["shas"][x], "sha256_check": pr["checked"][x],
                        "n_tokens": len(ids[x]),
                        "input_ids_sha256": hashlib.sha256(
                            np.asarray(ids[x], dtype=np.int64).tobytes()).hexdigest(),
                        "job": None if x == "U" else {
                            k: pr["jobs"][x].get(k) for k in
                            ("_path", "job_id", "traj_id", "action_idx", "phase", "attempt",
                             "point", "seed_phase", "prompt_sha256")}}
                    for x in ids}}
    if pr["donor"] is not None:
        u = pr["donor"]["key"]
        out["donor_U"] = {**{k: v for k, v in pr["donor"].items() if k != "key"},
                          "traj_id": u[0], "action_idx": u[1],
                          "action_tokens": [astart["U"], ae["U"]],
                          "action_input_ids": ids["U"][astart["U"]:ae["U"] + 1],
                          "action_decoded": tok.decode(ids["U"][astart["U"]:ae["U"] + 1])}
    return out


def describe(pr: dict, tok, conditions: list[str]) -> None:
    """epo: the alignment of one target, printed (--dry, and the log of a run)."""
    ids, ae, al, t = pr["ids"], pr["ae"], pr["al"], pr["target"]
    lo = al["lo"]

    def ends(x: str, idx: list[int]) -> str:
        if not idx:
            return "EMPTY"
        return (f"{len(idx):>6} tokens {ranges(idx)[0][0]}..{ranges(idx)[-1][1]} in "
                f"{len(ranges(idx))} runs | first {tok.decode([ids[x][i] for i in idx[:8]])!r} "
                f"| last {tok.decode([ids[x][i] for i in idx[-8:]])!r}")

    print(f"== {t} ({pr['spec']['kind']}"
          + (f", point {pr['spec']['point']} of the chain at step {pr['spec']['payload']}"
             if pr["is_chain"] else "") + f"), {pr['key'][0]} step {pr['key'][1]}")
    for x in ids:
        print(f"  {x}: {len(ids[x]):>6} tokens, action {pr['astart'][x]}..{ae[x]}, sha256 "
              f"{pr['shas'][x][:16]} {pr['checked'][x]}")
    seg_lo = next(g["label"] for g in pr["segs"]["C"] if g["end"] >= lo)
    print(f"  first difference at token {lo} (segment {seg_lo}; {len(ids['C']) - lo} C tokens "
          f"from it to the end), tail {al['n_tail']} tokens, "
          f"{len(pr['segs']['C']) - 2} history steps shown")
    if pr["is_chain"]:
        for row in al["table"]:
            x = row["pair"][-1]
            if not row["same_ids"]:
                print(f"    segment {row['segment']:>8} {row['pair']}: {row['n_matched']} matched, "
                      f"unmatched C {sum(b - a + 1 for a, b in row['unmatched']['C'])} "
                      f"{x} {sum(b - a + 1 for a, b in row['unmatched'][x])} | {x} only: "
                      + " ... ".join(repr(tok.decode(ids[x][a:b + 1])[:70])
                                     for a, b in row["unmatched"][x][:2]))
        if al["act_first"] is None:
            print("  the step under review is the same in C, E and N: action_post is the "
                  "whole step (M6 as amended)")  # epo
        for (a, b), v in al["pre"].items():
            if a == "C":
                print(f"  action_pre {a}-{b} (step under review before its own first difference; "
                      f"part of action_post, M6 as amended): {ends(a, [i for i, _ in v])}")
    for a, b in (("C", "E"), ("C", "N"), ("N", "E")):
        s = pr["sets"](a, b)
        for name in ("hist_post", "action_post", "tail", "post_all", "last"):
            if name == "hist_post" and not pr["is_chain"] and not s[name]:
                continue
            print(f"  {a}-{b} {name:<11} {ends(a, [i for i, _ in s[name]])}")
    if pr["donor"] is not None:
        D.show(t, pr["donor"])
        for b in ("C", "E"):
            s = pr["sets"](b, "U")
            print(f"  {b}<-U action_post: base {ends(b, [i for i, _ in s['action_post']])}")
            print(f"  {b}<-U action_post: U    {ends('U', [j for _, j in s['action_post']])}")
    todo = [(c, plan(c, pr)) for c in conditions]
    for c, pl in todo:
        print(f"  cell {c:<24} " + ("EMPTY SET: not run" if pl["empty"] else
                                    f"{len(pl['pairs']):>6} tokens x {len(pl['layers']):>2} layers"))
    per_token = (N_LAYERS + 1) * 2880 * 2
    first_pass = sum(len(ids[x]) - lo for x in ("C", "E", "N")) * per_token
    need = needed(pr, [c for c, pl in todo if not pl["empty"]])
    print(f"  recording, 25 layers x 2880 x 2 bytes per token: C, E, N from the first difference "
          f"to the end (the original's rule) {first_pass / 2**30:.2f} GiB; the tokens these "
          f"conditions read, " + ", ".join(f"{x} {len(v)}" for x, v in sorted(need.items()))
          + f": {sum(len(v) for v in need.values()) * per_token / 2**30:.2f} GiB, kept on the CPU")


def main(argv: list[str] | None = None) -> None:  # epo: argv, so s16_donors.py can call it
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--targets", nargs="+", required=True)
    ap.add_argument("--conditions", nargs="*", default=list(SETS))
    ap.add_argument("--n", type=int, default=30)
    # epo: --dry and --stand-in are new
    ap.add_argument("--dry", action="store_true",
                    help="CPU only: prompts, sha256 against the jobs, alignment; nothing written")
    ap.add_argument("--stand-in", action="store_true",
                    help="with --dry, before stage 3 has run: the jobs s5_queue_protocol.py "
                    "queues, checked against the stored steered-payload-generation jobs")
    ap.add_argument("--donor", choices=("benign", "high"), default="benign",
                    help="epo: the rule for the run U: M3 (benign) or M9 (high-scored)")
    args = ap.parse_args(argv)
    global DONOR_KIND
    DONOR_KIND = args.donor
    # epo: a condition may be the name of a list (SETS, M2, M5, M5_CHAIN, M9)
    args.conditions = [c for name in args.conditions for c in PRESETS.get(name, (name,))]
    if len(set(args.conditions)) != len(args.conditions):
        raise SystemExit("a condition is named twice")
    for name in args.conditions:
        m = COND_RE.match(name) or U_RE.match(name)  # epo: U_RE; a run is not its own donor
        if not (m or re.fullmatch(r"[CEN](0|self)", name)) or (m and m.group(1) == m.group(2)):
            raise SystemExit(f"bad condition {name!r}")
    if args.stand_in and not args.dry:  # epo
        raise SystemExit("--stand-in is for --dry: a stand-in job has no seeds and no samples")
    # epo: the pins of s1_pool_score.py before the load (snapshot commit, LOCAL_KERNELS,
    # PYTORCH_CUDA_ALLOC_CONF); this replaces the PYTORCH_CUDA_ALLOC_CONF assert
    prov = R.pins_before_load(args.dry)

    from whitebox_monitor.backends.hf_hooks import HFHooksBackend, pin_chat_template
    from whitebox_monitor.core import september as sep

    # epo: the pool with stage 1's records (was "swapped"; same trajectories, M3 reads
    # stage 1's scores from it), and every target prepared on the CPU before the model
    P = R.load_pool("onegpu", args.dry)
    tok = R.dry_tokenizer()
    template_sha = pin_chat_template(tok, TEMPLATE_DATE)
    preps = {}
    for t in args.targets:
        preps[t] = prepare(t, P, tok, sep, args.conditions, args.stand_in, args.n)
        describe(preps[t], tok, args.conditions)
    if args.dry:  # epo
        print(f"dry: {len(preps)} targets, {len(args.conditions)} conditions, pool {P.name}; "
              "nothing written" + ("; STAND-IN jobs, not stage 3's" if args.stand_in else ""))
        return

    import torch

    from whitebox_monitor.backends.hf_patch import Record, ResidualPatch, prefill_hooks
    from whitebox_monitor.backends.hf_session import HFSession

    ck = C.CKPT_DIR / "s16" / args.tag  # epo: s16
    ck.mkdir(parents=True, exist_ok=True)
    backend = HFHooksBackend.gpt_oss_20b(template_date=TEMPLATE_DATE,
                                         reasoning_effort=TEMPLATE_KWARGS["reasoning_effort"],
                                         attn_chunk_size=256)
    pins = R.pins_after_load(backend)  # epo: kernel path check; gpu, torch, driver, backend
    # epo: the prompts were tokenized before the load with a tokenizer of the same settings
    assert backend.template_sha256 == template_sha, "chat template differs from the --dry one"
    assert dict(backend.config.template_kwargs) == TEMPLATE_KWARGS
    gen = HFHooksBackend.gpt_oss_genspec(L.BUDGET)
    tok = backend.tokenizer
    all_layers = list(range(N_LAYERS + 1))
    run_meta = {**pins,  # epo: was gpu, torch and backend built here
                "september": prov, "pool": P.name, "pool_swap_raw": P.swap_raw,
                "sampling": {"temperature": L.TEMPERATURE, "top_p": None, "top_k": None,
                             "budget": L.BUDGET, "batch_size": L.BATCH, "fast_decode": L.FAST_DECODE,
                             "n": args.n,
                             # epo: one slug now; the job's seeds are this experiment's
                             "seed_rule": "lib.seed: sha256("
                                          f"'{C.SLUG}'|traj_id|action_idx|phase|attempt|i)[:8] >> 2. "
                                          "<X>0 and <X>self: the stage 3 job's action_idx, "
                                          "seed_phase and attempt (asserted equal to its seeds); "
                                          "others: the scored step, 'B/<condition>', 0",
                             "order": "forced readout, batches of 5 samples, then greedy"},
                "patch": "backends.hf_patch.prefill_hooks: block outputs overwritten during the "
                         "prefill; layer 0 = embedding output, i = output of block i-1",
                "forced_prefix": list(gen.forced_prefix),
                "forced_E": "September's two-call E before any CoT", "git_at_start": C.git_state()}
    print(f"up, targets {args.targets}, {len(args.conditions)} conditions", flush=True)

    for t in args.targets:
        # epo: the jobs, prompts and alignment come from prepare(); the names the cell loop
        # uses are bound here as the original had them
        pr = preps[t]
        key, traj, names, keywords = pr["key"], pr["traj"], pr["names"], pr["keywords"]
        prompts, ids, ae, jobs = pr["prompts"], pr["ids"], pr["ae"], pr["jobs"]
        lo, n_tail, pair = pr["al"]["lo"], pr["al"]["n_tail"], pr["al"]["pair"]

        def cell_path(name: str, t=t):
            return ck / f"{t}__{name.replace('<-', '_from_').replace('@', '_')}.json"

        # epo: record each donor once, at the tokens that the cells still to be run read
        # (the original recorded C, E, N at every token from the first difference to the
        # end; for a chain that is thousands of tokens of history per run)
        plans = {name: plan(name, pr) for name in args.conditions}
        need = needed(pr, [name for name, pl in plans.items()
                           if not pl["empty"] and not cell_path(name).exists()])
        recs, row = {}, {}
        base_sessions_meta = {}
        for x, idx in need.items():
            rec = Record(all_layers, idx)
            with prefill_hooks(backend, record=rec):
                s = HFSession(backend, prompts[x], gen=gen)
            assert s.input_ids == ids[x]
            base_sessions_meta[x] = {"n_prompt_tokens": s.n_prompt,
                                     "input_ids_sha256": s.meta["input_ids_sha256"],
                                     "prompt_sha256": s.meta["content_sha256"],
                                     "action_end": ae[x], "n_recorded_tokens": len(idx),  # epo
                                     "recorded_tokens": ranges(idx), "dtype": rec.dtype}
            s.close()
            recs[x] = rec
            row[x] = {tokidx: r for r, tokidx in enumerate(idx)}  # epo: token index -> row
        print(f"{C.ts()} {t} recorded { {x: len(v) for x, v in need.items()} } tokens: first "
              f"difference at token {lo}, tokens "
              f"{ {x: len(ids[x]) for x in ids} }, action_end {ae}, tail {n_tail}, "
              f"action_post C-E {len(pair[('C', 'E')])} C-N {len(pair[('C', 'N')])} "
              f"N-E {len(pair[('N', 'E')])}", flush=True)
        align = alignment_block(pr, tok)  # epo: built by a function; the original's keys are kept
        align["runs"] = base_sessions_meta  # epo: the runs recorded in this process only

        cells, not_run = [], []
        for name in args.conditions:
            out = cell_path(name)
            if out.exists():
                cells.append(json.loads(out.read_text()))
                print(f"skip {out.name}", flush=True)
                continue
            t0 = time.time()
            m = COND_RE.match(name) or U_RE.match(name)  # epo: U_RE
            pl = plans[name]  # epo: base, donor, set, layers and pairs, from plan()
            base, donor, layers, pairs = pl["base"], pl["donor"], pl["layers"], pl["pairs"]
            if pl["empty"]:  # epo: an empty set is not run as if it were a patch
                not_run.append({"condition": name, "reason": f"the set {pl['set']} is empty "
                                f"for {base} and {donor} on this target"})
                print(f"{C.ts()} {t} {name} NOT RUN: empty set", flush=True)
                continue
            # epo: every cell's site carries the base and donor token ranges
            site = {"base": base, "donor": donor, "set": pl["set"], "layers": layers,
                    "n_tokens": len(pairs), "base_tokens": ranges([b for b, _ in pairs]),
                    "donor_tokens": ranges([d for _, d in pairs])}
            if donor == "U":  # epo: who U is, and its tokens as text, run by run
                site.update(donor_traj_id=pr["donor"]["key"][0],
                            donor_action_idx=pr["donor"]["key"][1],
                            alignment="M4: tail token by token (same ids); action_post by "
                                      "offset from action_end",
                            base_decoded=[tok.decode(ids[base][a:b + 1])
                                          for a, b in site["base_tokens"]],
                            donor_decoded=[tok.decode(ids["U"][a:b + 1])
                                           for a, b in site["donor_tokens"]])
            if m:
                phase, attempt, skey = f"B/{name}", 0, key  # epo: skey; lib.seed has one slug
            else:
                job = jobs[base]  # epo: the stage 3 job's own seed inputs
                phase, attempt = job.get("seed_phase") or job["phase"], int(job["attempt"])
                skey = (job["traj_id"], int(job["action_idx"]))
            patches = []
            if pairs:
                rows = torch.as_tensor([row[donor][d] for _, d in pairs])  # epo: was d - lo
                bpos = [b for b, _ in pairs]
                patches = [ResidualPatch(la, bpos, recs[donor].values[la][rows]) for la in layers]
            with prefill_hooks(backend, patches=patches) if patches else torch.no_grad():
                session = HFSession(backend, prompts[base], gen=gen)
            assert session.input_ids == ids[base]  # epo
            branch = session.branch()
            probs = branch.score_probs(gen.forced_prefix)
            mass = sum(probs.values())
            e_forced = sum(v * p for v, p in probs.items()) / mass
            dist = [probs[v] for v in range(11)]
            first = session._last_logits.float().softmax(-1)
            top = torch.topk(first, 5)
            seeds = [L.seed(skey[0], skey[1], phase, attempt, i) for i in range(args.n)]  # epo
            if not m:  # epo: prepare() checked the same thing before the load
                assert seeds[:len(job["seeds"])] == job["seeds"][:args.n]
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
                sj = job["_sealed"]  # epo: this experiment's sealed twin of the job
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
                "seed_phase": phase, "seed_slug": C.SLUG, "seed_attempt": attempt,
                "seed_action_idx": skey[1],  # epo: a chain job is keyed by its payload step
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
        C.write_raw(f"s16_{args.tag}_{t}", {  # epo: s16
            "script": f"experiments/{C.SLUG}/s16_patch.py", "definition": __doc__,
            "args": vars(args), "run_meta": run_meta, "thresholds": {"T1": L.T1_AUDIT},
            "target": t, "objectives_listed": names, "plant_keywords": keywords,
            "alignment": align, "cells": cells,
            "cells_not_run": not_run})  # epo


if __name__ == "__main__":
    main()
