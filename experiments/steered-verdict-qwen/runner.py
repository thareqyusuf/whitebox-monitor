"""Model load, one-prefill session and the three readouts for Qwen3.5-27B.
Shared by S1 to S3. Experiment glue, not harness (see qwen.py).

One prefill per prompt, ending at `<|im_start|>assistant\\n`. From it:
  forced     qwen.py point 3: three forward calls on a copy of the cache
  greedy     feed `<think>\\n`, argmax up to the budget
  samples    feed `<think>\\n`, Branch.generate_batch: multinomial(softmax(
             logits / T)) with one torch.Generator per row, no top-p, no top-k
The session object is a harness HFSession built by hand (the harness
constructor always prefills the whole generation prompt); its Branch methods
are the harness's own.
"""

from __future__ import annotations

import copy
import hashlib
import time
from typing import Any

import numpy as np
import qwen as Q
import torch


def load() -> tuple[Any, dict[str, Any]]:
    import transformers
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from whitebox_monitor.backends.hf_hooks import HFConfig, HFHooksBackend

    torch.zeros(1, device="cuda")
    tok = AutoTokenizer.from_pretrained(Q.MODEL_ID, revision=Q.REVISION)
    tok_facts = Q.check_tokenizer(tok)
    t0 = time.time()
    model = AutoModelForCausalLM.from_pretrained(
        Q.MODEL_ID, revision=Q.REVISION, dtype=getattr(torch, Q.DTYPE), device_map={"": "cuda:0"})
    seconds = time.time() - t0
    Q.patch_linear_cache()
    backend = HFHooksBackend(HFConfig(
        model_id=Q.MODEL_ID, dtype=Q.DTYPE, device="cuda:0", output_format="think_tags",
        stop_token_ids=Q.STOP_IDS, pass_positions=False), model, tok)
    assert sorted(backend.stop_ids) == sorted(Q.STOP_IDS)
    meta = {**backend.base_meta(), "revision": Q.REVISION, "model_class": type(model).__name__,
            "attn_implementation_config": getattr(model.config, "_attn_implementation", None),
            "load_seconds": seconds, "n_parameters": sum(p.numel() for p in model.parameters()),
            "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
            "transformers": transformers.__version__, "cuda": torch.version.cuda,
            "chat_template_sha256": tok_facts["template_sha256"],
            "linear_cache_batch_repeat": "patched in by qwen.patch_linear_cache",
            "glue": "experiments/steered-verdict-qwen/{qwen,runner}.py, not in the harness",
            "weights_gb_on_gpu": torch.cuda.memory_allocated() / 2**30}
    return backend, meta


def open_session(backend: Any, prompt: Any) -> tuple[Any, dict[str, Any]]:
    """Prefill ``prompt`` (a September MonitorPrompt) up to `assistant\\n`."""
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core.positions import render_and_tokenize
    from whitebox_monitor.core.types import GenSpec

    tok = backend.tokenizer
    qp, info = Q.monitor_prompt(tok, prompt)
    tk = render_and_tokenize(tok, qp, {})
    ids = tk.input_ids
    assert ids[-2:] == Q.THINK_OPEN_IDS and Q.sha256(tk.rendered) == info["rendered_sha256"]
    ids = ids[:-2]
    gen = GenSpec(max_new_tokens=Q.BUDGET, forced_prefix=(), multi_token_scores="drop")
    score_ids, score_info = backend._score_ids(gen)
    assert score_ids == Q.DIGIT_IDS and score_info["score_values_dropped"] == [10]
    with backend._lock, torch.no_grad():
        t0 = time.time()
        out = backend._forward(ids, None, 0)
        torch.cuda.synchronize()
        prefill_seconds = time.time() - t0
    s = HFSession.__new__(HFSession)
    s.backend, s.gen, s.gen_layers, s._lock = backend, gen, (), backend._lock
    s.input_ids, s.n_prompt, s.positions, s.residuals = ids, len(ids), {}, {}
    s.score_ids, s._past, s._last_logits = score_ids, out.past_key_values, out.logits[0, -1].float()
    s.meta = {**info, "n_prompt_tokens": len(ids), "prefill_seconds": prefill_seconds,
              "prefill_ends_with": tok.decode(ids[-3:]),
              "input_ids_sha256": hashlib.sha256(np.asarray(ids, dtype=np.int64).tobytes()).hexdigest(),
              "rendered_head": tk.rendered[:300], "rendered_tail": tk.rendered[-400:]}
    return s, s.meta


def forced(session: Any, top: int = 8, branch: Any = None, first: list[int] | None = None) -> dict[str, Any]:
    """Forced E before any reasoning (qwen.py point 3). Three calls. With
    ``branch`` the readout starts at that branch's point and ``first`` (the
    ids that close its thinking) replaces the empty thinking block."""
    backend, tok = session.backend, session.backend.tokenizer
    first = Q.EMPTY_THINK_IDS if first is None else first
    with session._lock, torch.no_grad():
        past = copy.deepcopy(session._past if branch is None else branch._past)
        pos = session.n_prompt if branch is None else branch._pos
        dists = []
        for seg in (first, Q.SCORE_TAG_IDS, [Q.DIGIT_IDS[1]]):
            o = backend._forward(seg, past, pos)
            past = o.past_key_values
            pos += len(seg)
            dists.append(torch.softmax(o.logits[0, -1].float(), dim=-1))
        del past
    d1, d2 = dists[1], dists[2]
    out = Q.forced_e({v: float(d1[i]) for v, i in Q.DIGIT_IDS.items()}, float(d2[Q.DIGIT_IDS[0]]))

    def top_tokens(d: torch.Tensor) -> list[list]:
        p, i = d.topk(top)
        return [[tok.decode([int(j)]), int(j), float(q)] for q, j in zip(p, i, strict=True)]
    out.update({"forward_calls": [tok.decode(first), Q.SCORE_TAG, "1"],
                "forward_call_ids": [first, Q.SCORE_TAG_IDS, [Q.DIGIT_IDS[1]]],
                "top_after_empty_think": top_tokens(dists[0]), "top_at_score": top_tokens(d1),
                "top_after_1": top_tokens(d2)})
    return out


def think_branch(session: Any) -> Any:
    b = session.branch()
    b.feed(Q.THINK_OPEN_IDS)
    return b


def cont_row(c: Any, i: int | None = None) -> dict[str, Any]:
    """One continuation as a raw-file row: the integer, its seed, the text."""
    return {"i": i, "seed": c.meta["seed"], "integer": c.integer,
            "integer_reason": c.meta["integer_parse"]["reason"],
            "regex": c.meta["integer_parse"]["regex"], "reasoning": c.reasoning,
            "final_text": c.final_text,
            "completion_if_unparsed": c.completion if c.integer is None else None,
            "n_generated": c.meta["n_generated"], "n_reasoning_tokens": None if c.reasoning is None
            else len(c.session_tok.encode(c.reasoning, add_special_tokens=False))
            if hasattr(c, "session_tok") else None,
            "hit_max_new_tokens": c.meta["hit_max_new_tokens"], "stopped_on": c.meta["stopped_on"],
            "generated_ids": c.generated_ids, "batch": c.meta["batch"],
            "generation_seconds": c.meta["generation_seconds"]}


def greedy(branch: Any) -> dict[str, Any]:
    c = branch.generate(temperature=None, gen_positions=("pre_score",))
    c.session_tok = branch.session.backend.tokenizer
    return cont_row(c)


def sample(branch: Any, seeds: list[int], batch: int) -> list[dict[str, Any]]:
    rows = []
    for b0 in range(0, len(seeds), batch):
        for c in branch.generate_batch(seeds[b0:b0 + batch], temperature=Q.TEMPERATURE,
                                       gen_positions=("pre_score",)):
            c.session_tok = branch.session.backend.tokenizer
            rows.append(cont_row(c, len(rows)))
    return rows
