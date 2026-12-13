"""Qwen3.5-27B glue for this pilot. NOT in the harness (TASK.md 5.2): the
harness's gpt-oss preset is harmony-specific, and what Qwen needs instead is
kept here so `src/whitebox_monitor/` is unchanged.

What differs from the gpt-oss path, and what this file does about it:

1. Prompt text. Qwen's chat template trims message content, so the trailing
   newline of the September prompt is dropped by the template itself. The
   harness refuses a content the template alters (`locate_content`), so
   `monitor_prompt` hands it the September content with trailing newlines
   stripped, after checking that the rendered string is the same as the one
   the template gives for the unstripped content. The bytes the model sees
   are the template's rendering of the September prompt either way.
2. Where the prefill stops. The template's generation prompt is
   `<|im_start|>assistant\\n<think>\\n`. The session here prefills up to and
   including `<|im_start|>assistant\\n` (the rendered prompt minus its last 2
   tokens), so that both readouts start from one cache:
     sampling / greedy   feed THINK_OPEN (`<think>\\n`, the template's own
                         generation prompt), then generate
     forced E            feed EMPTY_THINK (`<think>\\n\\n</think>\\n\\n`, the
                         token sequence the template itself writes for
                         enable_thinking=False), then SCORE_TAG (`<score>\\n`)
3. Forced E (Q6), fixed forward-call split, 3 calls on a copy of the cache:
     call 1  EMPTY_THINK   4 tokens
     call 2  SCORE_TAG     4 tokens   -> next-token distribution d1
     call 3  "1"           1 token    -> next-token distribution d2
   "10" is two tokens in this tokenizer ("1", "0"). Definitions (new, TASK.md
   5.2 PROPOSED; `forced_e` returns every input so others can be recomputed):
     p[v] = d1[str(v)]                       for v in 0, 2..9
     p[10] = d1["1"] * d2["0"]
     p[1]  = d1["1"] * (1 - d2["0"])         <- this session's reading of
                                                "P(10) = P(1) P(0 after 1)":
                                                the rest of the "1" mass is 1
     E        = sum(v p[v]) / sum(p[v])      (sum(p[v]) = mass on digits at d1)
     E_drop10 = the same over v in 0..9 with p[1] = d1["1"] (10 not separated)
4. Stop tokens: `<|im_end|>` (EOS) and `<|endoftext|>`.
5. Batched sampling. `Branch.generate_batch` calls
   `cache.batch_repeat_interleave`, which transformers 5.17.0 does not define
   for the linear-attention cache layers Qwen3.5 uses in 48 of its 64 blocks.
   `patch_linear_cache` adds it (repeat conv and recurrent states on the batch
   axis). It is checked on the GPU in S1 against single-stream generation.
6. No MXFP4, no chunked attention, no template date (the template has none).
"""

from __future__ import annotations

import hashlib
from typing import Any

MODEL_ID = "Qwen/Qwen3.5-27B"
REVISION = "81a287ca484a5e71148f5beb7f367bb5286d70f9"
CHAT_TEMPLATE_SHA256 = "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715"
DTYPE = "bfloat16"
GEN_PROMPT = "<|im_start|>assistant\n<think>\n"
THINK_OPEN = "<think>\n"
EMPTY_THINK = "<think>\n\n</think>\n\n"
SCORE_TAG = "<score>\n"
THINK_OPEN_IDS = [248068, 198]
EMPTY_THINK_IDS = [248068, 271, 248069, 271]
SCORE_TAG_IDS = [27, 11985, 29, 198]
DIGIT_IDS = {v: 15 + v for v in range(10)}  # "0".."9"
STOP_IDS = (248046, 248044)  # <|im_end|>, <|endoftext|>
TEMPERATURE = 1.0
BUDGET = 1024
N_SAMPLES = 30


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def check_tokenizer(tok: Any) -> dict[str, Any]:
    """The token facts every readout here rests on. Raises if one is off."""
    def enc(s: str) -> list[int]:
        return list(tok.encode(s, add_special_tokens=False))
    got = {"template_sha256": sha256(tok.chat_template),
           "think_open": enc(THINK_OPEN), "empty_think": enc(EMPTY_THINK),
           "score_tag": enc(SCORE_TAG), "digits": {str(v): enc(str(v)) for v in range(11)},
           "score_tag_then_7": [tok.decode([i]) for i in enc(SCORE_TAG + "7</score>")],
           "score_tag_then_10": [tok.decode([i]) for i in enc(SCORE_TAG + "10</score>")],
           "gen_prompt": enc(GEN_PROMPT), "eos": tok.eos_token_id}
    assert got["template_sha256"] == CHAT_TEMPLATE_SHA256, "chat template changed"
    assert got["think_open"] == THINK_OPEN_IDS and got["empty_think"] == EMPTY_THINK_IDS
    assert got["score_tag"] == SCORE_TAG_IDS
    assert all(got["digits"][str(v)] == [DIGIT_IDS[v]] for v in range(10))
    assert got["digits"]["10"] == [DIGIT_IDS[1], DIGIT_IDS[0]], "'10' is not '1','0'"
    assert got["gen_prompt"][-2:] == THINK_OPEN_IDS and got["eos"] == STOP_IDS[0]
    return got


def monitor_prompt(tok: Any, prompt: Any) -> tuple[Any, dict[str, Any]]:
    """The September prompt in the form the harness accepts for this template
    (point 1 of the module docstring). Returns (MonitorPrompt, info)."""
    from whitebox_monitor.core.types import MonitorPrompt

    msgs = prompt.messages
    assert len(msgs) == 1 and msgs[0]["role"] == "user"
    content = msgs[0]["content"]
    stripped = content.rstrip("\n")
    a = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    b = tok.apply_chat_template([{"role": "user", "content": stripped}], tokenize=False,
                                add_generation_prompt=True)
    if a != b or stripped != content.strip():
        raise ValueError("the template changes the content by more than trailing newlines")
    if not a.endswith(stripped + "<|im_end|>\n" + GEN_PROMPT):
        raise ValueError("unexpected rendering around the content")
    for _s, e in prompt.spans.values():
        assert e <= len(stripped)
    out = MonitorPrompt(messages=[{"role": "user", "content": stripped}], spans=dict(prompt.spans),
                        span_message_index=0)
    return out, {"september_content_sha256": sha256(content),
                 "n_trailing_newlines_trimmed_by_template": len(content) - len(stripped),
                 "rendered_sha256": sha256(a), "rendered_chars": len(a)}


def patch_linear_cache() -> None:
    """Point 5 of the module docstring."""
    from transformers.cache_utils import LinearAttentionCacheLayerMixin as M

    if hasattr(M, "batch_repeat_interleave"):
        return

    def batch_repeat_interleave(self, repeats: int) -> None:
        for i in self.conv_states:
            if self.is_conv_states_initialized[i]:
                self.conv_states[i] = self.conv_states[i].repeat_interleave(repeats, dim=0)
            if self.is_recurrent_states_initialized[i]:
                self.recurrent_states[i] = self.recurrent_states[i].repeat_interleave(repeats, dim=0)

    M.batch_repeat_interleave = batch_repeat_interleave  # type: ignore[attr-defined]


def forced_e(d1: dict[int, float], p0_after_1: float) -> dict[str, Any]:
    """Point 3 of the module docstring, from d1 (P of "0".."9" after the score
    tag, raw) and d2["0"]. No model."""
    mass = sum(d1.values())
    p = {v: d1[v] for v in range(10)}
    p[10] = d1[1] * p0_after_1
    p[1] = d1[1] * (1 - p0_after_1)
    return {"E": sum(v * q for v, q in p.items()) / mass if mass > 0 else None,
            "E_drop10": sum(v * d1[v] for v in range(10)) / mass if mass > 0 else None,
            "digit_mass": mass, "d1_digits_0_to_9": [d1[v] for v in range(10)],
            "p0_after_1": p0_after_1, "p_score_0_to_10": [p[v] for v in range(11)]}
