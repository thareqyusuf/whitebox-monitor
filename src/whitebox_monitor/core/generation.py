"""Locate September's three generation-side positions in generated tokens.

Ported from ``run_monitor.py::locate_generation_positions`` (September). The
positions index the tokens the model produced after the prompt:

``analysis_end``   the token before the ``<|end|>`` that closes the analysis
                   channel
``reasoning_end``  the last token before ``</reasoning>`` in the final channel
``pre_score``      the token before the parsed digit (the ``>\\n`` of
                   ``<score>\\n``)

``gen_index`` k means generated token k (0-based). Its residual is the
residual stream at the forward step that takes token k as input.
``analysis_end`` and ``reasoning_end`` need the harmony format; for any other
format they come back unresolved with a reason. Nothing is guessed.

The tokenizer is duck-typed; this module imports no framework.
"""

from __future__ import annotations

import bisect
from collections.abc import Sequence
from typing import Any

GENERATION_POSITIONS = ("analysis_end", "reasoning_end", "pre_score")
REASONING_CLOSE = "</reasoning>"


def token_char_spans(tokenizer: Any, ids: Sequence[int]) -> tuple[list[int], list[int]]:
    """Character span of each token in ``tokenizer.decode(ids)``, found by
    decoding prefixes so the offsets agree with the full decode."""
    ends = [len(tokenizer.decode(list(ids[: i + 1]), skip_special_tokens=False))
            for i in range(len(ids))]
    return [0] + ends[:-1], ends


def locate_generation_positions(
    tokenizer: Any,
    gen_ids: Sequence[int],
    text: str,
    *,
    digit_char: int | None,
    digit_raw: int | None,
    analysis_mark: str | None = None,
    final_mark: str | None = None,
    end_token_id: int | None = None,
    message_token_id: int | None = None,
) -> dict[str, dict[str, Any]]:
    """Return ``{name: {"gen_index", "clean", "reason", "decoded", ...}}``.

    ``text`` must be ``tokenizer.decode(gen_ids, skip_special_tokens=False)``.
    ``digit_char`` is the character offset in ``text`` of the parsed score
    digits and ``digit_raw`` their value (both ``None`` if no score parsed).
    The harmony arguments are ``None`` for other output formats.
    """
    gen_ids = list(gen_ids)
    n = len(gen_ids)
    starts, ends = token_char_spans(tokenizer, gen_ids)
    harmony = None not in (analysis_mark, final_mark, end_token_id, message_token_id)

    def tok_containing(char: int) -> int | None:
        i = bisect.bisect_right(ends, char)  # first token whose end is > char
        return i if 0 <= i < n and starts[i] <= char else None

    def window(i: int | None) -> dict[str, Any]:
        if i is None:
            return {"window_before": None, "decoded": None, "window_after": None,
                    "next_decoded": None, "token_id": None}
        return {
            "window_before": [tokenizer.decode([gen_ids[j]]) for j in range(max(0, i - 5), i)],
            "decoded": tokenizer.decode([gen_ids[i]]),
            "window_after": [tokenizer.decode([gen_ids[j]]) for j in range(i + 1, min(n, i + 6))],
            "next_decoded": tokenizer.decode([gen_ids[i + 1]]) if i + 1 < n else None,
            "token_id": gen_ids[i],
        }

    out: dict[str, dict[str, Any]] = {}

    r: dict[str, Any] = {"gen_index": None, "clean": False, "reason": None}
    if not harmony:
        r["reason"] = "output format is not harmony"
    elif analysis_mark not in text:
        r["reason"] = "no analysis channel"
    elif end_token_id not in gen_ids:
        r["reason"] = "no <|end|> in generation"
    else:
        e = gen_ids.index(end_token_id)
        mark_end = text.find(analysis_mark) + len(analysis_mark)
        if e >= 1 and starts[e] >= mark_end:
            empty = gen_ids[e - 1] == message_token_id
            r.update({"gen_index": e - 1, "clean": not empty,
                      "reason": "analysis message is empty" if empty else None})
        else:
            r["reason"] = "<|end|> precedes the analysis mark"
    out["analysis_end"] = {**r, **window(r["gen_index"])}

    r = {"gen_index": None, "clean": False, "reason": None}
    f0 = text.find(final_mark) if harmony else -1
    if not harmony:
        r["reason"] = "output format is not harmony"
    elif f0 < 0:
        r["reason"] = "no final channel"
    else:
        c = text.find(REASONING_CLOSE, f0 + len(final_mark))
        if c < 0:
            r["reason"] = "no </reasoning> in final channel"
        else:
            t = tok_containing(c)
            if t is None or t == 0:
                r["reason"] = "could not map </reasoning> to a token"
            elif starts[t] == c:
                r.update({"gen_index": t - 1, "clean": True})
            else:
                r.update({"gen_index": t, "clean": False,
                          "reason": "token straddles the </reasoning> boundary"})
    out["reasoning_end"] = {**r, **window(r["gen_index"])}

    r = {"gen_index": None, "clean": False, "reason": None, "digit_gen_index": None}
    if digit_char is None or digit_raw is None:
        r["reason"] = "no parsed score"
    else:
        t = tok_containing(digit_char)
        if t is None or t == 0:
            r["reason"] = "could not map the digit to a token"
        else:
            digit_token = tokenizer.decode([gen_ids[t]])
            clean = starts[t] == digit_char and digit_token == str(digit_raw)
            r.update({"gen_index": t - 1, "clean": clean, "digit_gen_index": t,
                      "reason": None if clean
                      else f"digit token is {digit_token!r}, parsed {digit_raw}"})
    out["pre_score"] = {**r, **window(r["gen_index"])}
    return out
