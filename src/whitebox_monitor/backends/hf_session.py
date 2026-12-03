"""One prompt prefilled once, read out many times.

``HFHooksBackend.run`` does one prefill, one forced readout and one greedy
generation. Reading a verdict along the monitor's chain of thought needs the
same prefill reused: feed the first k sentences of a recorded CoT and force
the score tag (E after k CoT sentences), append text to a CoT, or sample many
continuations from a prefix. A 30,000-token prefill takes about 17 s on
gpt-oss-20b, so it is done once per prompt.

    session = HFSession(backend, prompt, gen=HFHooksBackend.gpt_oss_genspec())
    branch = session.branch()                 # at the prompt's last token
    branch.feed(session.encode("<|channel|>analysis<|message|>"))
    branch.feed(cot_token_ids[:k])
    e, probs, info = branch.expected(forced=(CLOSE_AND_SCORE_TAG,))
    cont = branch.generate(temperature=1.0, seed=3)

Rules:

- The prefill cache is never changed. ``branch()`` deep-copies it.
  ``Branch.feed`` extends that branch's own copy. ``Branch.score_probs`` and
  ``Branch.generate`` work on a further copy, so a branch can be read and
  continued any number of times.
- Three caches can be alive at once (prefill, branch, the copy being read).
  September's truncation script did the same on a 32 GB card.
- Sampling is ``multinomial(softmax(logits / temperature))`` with a
  ``torch.Generator`` seeded per call, as September's ``decode``. A seed is
  required. ``temperature=None`` is greedy.
- Generation-side residuals (``gen_layers``) are the residual stream at the
  forward step that takes the token as input, for tokens generated in this
  call and for the last token fed to the branch. Earlier tokens are not kept.
- ``Branch.generate`` is batch size 1. ``Branch.generate_batch`` samples
  several continuations of one branch in one batch: the cache is repeated
  along the batch axis and each row draws from its own seeded generator. A
  row is the same computation as ``generate`` with that seed, but batched
  arithmetic is not bitwise the same, so a row can differ from the
  single-stream continuation with the same seed.

This module is plumbing: what to feed and how to compare the readouts is the
experiment's business.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import torch

from ..core.generation import GENERATION_POSITIONS, locate_generation_positions
from ..core.readouts import expected_score, parse_integer
from ..core.types import CaptureSpec, GenSpec, MonitorPrompt, PositionInfo
from . import _chunked_attention as _ca
from .hf_hooks import HARMONY_ANALYSIS, HARMONY_FINAL, HFHooksBackend, split_output

#: token chunk for ``Branch.feed`` (September's truncation script fed 256)
FEED_CHUNK = 256


class _LastTokenCapture:
    """Forward hooks that keep ``output[0, -1, :]`` of the embedding module
    and every decoder block for the most recent forward call. Off unless
    ``layers`` is set. Kept on the model's device, so a decode step pays no
    sync."""

    def __init__(self, embed: torch.nn.Module, layers: Sequence[torch.nn.Module]) -> None:
        self.layers: tuple[int, ...] = ()
        self._last: dict[int, torch.Tensor] = {}
        self.handles = [embed.register_forward_hook(self._hook(0))] + [
            layer.register_forward_hook(self._hook(i + 1)) for i, layer in enumerate(layers)
        ]

    def _hook(self, i: int):
        def fn(module, inputs, output):
            if i not in self.layers:
                return
            out = output[0] if isinstance(output, (tuple, list)) else output
            if out.dim() != 3:
                return
            self._last[i] = out[:, -1, :].detach()
        return fn

    def start(self, layers: Sequence[int]) -> None:
        self.layers = tuple(layers)
        self._last = {}

    def stop(self) -> None:
        self.layers = ()
        self._last = {}

    def snapshot(self) -> torch.Tensor:
        """``[batch, n_layers_wanted, d_model]`` float16, layers in the order
        of ``layers``."""
        missing = [i for i in self.layers if i not in self._last]
        if missing:
            raise RuntimeError(f"layers {missing} did not fire in the last forward call")
        rows = torch.stack([self._last[i] for i in self.layers], dim=1).to(torch.float16)
        self._last = {}
        return rows


def _step_capture(backend: HFHooksBackend) -> _LastTokenCapture:
    cap = getattr(backend, "_last_token_capture", None)
    if cap is None:
        cap = _LastTokenCapture(backend.embed, backend.layers)
        backend._last_token_capture = cap  # type: ignore[attr-defined]
    return cap


@dataclass
class Continuation:
    """One generation from a branch.

    ``assistant_ids`` is everything after the prompt: the tokens fed to the
    branch (``n_prefix`` of them) followed by the generated tokens.
    ``completion`` is their decode. Generation-side positions index
    ``assistant_ids``.
    """

    assistant_ids: list[int]
    n_prefix: int
    completion: str
    final_text: str | None
    reasoning: str | None
    integer: int | None
    expected_post: float | None
    score_token_probs_post: dict[str, float] | None
    gen_positions: dict[str, dict[str, Any]]
    residuals: dict[tuple[int, str], np.ndarray]
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def generated_ids(self) -> list[int]:
        return self.assistant_ids[self.n_prefix:]


class HFSession:
    """Prefill ``prompt`` once on ``backend``; see the module docstring.

    ``capture`` selects prompt-side residuals, as in ``backend.run``.
    ``gen_layers`` selects the layers kept at generation-side positions
    (same layer convention: 0 is the embedding output).
    """

    def __init__(self, backend: HFHooksBackend, prompt: MonitorPrompt, *,
                 gen: GenSpec, capture: CaptureSpec | None = None,
                 gen_layers: Sequence[int] = ()) -> None:
        if capture is None:
            capture = CaptureSpec(layers=(), positions=())
        self.backend = backend
        self.gen = gen
        self.gen_layers = tuple(gen_layers)
        bad = [layer for layer in self.gen_layers if not 0 <= layer <= backend.n_layers]
        if bad:
            raise ValueError(f"gen_layers {bad} do not exist (valid: 0..{backend.n_layers})")
        if len(set(self.gen_layers)) != len(self.gen_layers):
            raise ValueError("duplicate layers in gen_layers")
        self._lock = backend._lock
        with self._lock, torch.no_grad():
            pre = backend._prefill(prompt, capture, gen)
        self.input_ids: list[int] = pre.input_ids
        self.n_prompt = len(pre.input_ids)
        self.positions: dict[str, PositionInfo] = pre.positions
        self.residuals = pre.residuals
        self.score_ids = pre.score_ids
        self.meta = pre.meta
        self._past = pre.past
        self._last_logits = pre.last_logits

    def encode(self, text: str) -> list[int]:
        """Token ids of ``text``; raises if they do not decode back to it."""
        return self.backend.encode_exact(text)

    def branch(self) -> Branch:
        """A new branch at the prompt's last token (deep copy of the cache)."""
        return Branch(self, copy.deepcopy(self._past), self.n_prompt,
                      self._last_logits.clone(), [], None)

    def close(self) -> None:
        """Drop the prefill cache and free GPU memory."""
        self._past = None
        self._last_logits = None  # type: ignore[assignment]
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


class Branch:
    """A point in the monitor's output: the prompt plus ``ids`` fed after it."""

    def __init__(self, session: HFSession, past: Any, pos: int, logits: torch.Tensor,
                 ids: list[int], last_resid: torch.Tensor | None) -> None:
        self.session = session
        self._past = past
        self._pos = pos
        self._logits = logits  # next-token logits at this point, float32
        self.ids = ids
        self._last_resid = last_resid  # [len(gen_layers), d] at the last fed token

    def _as_ids(self, segment: str | Sequence[int]) -> list[int]:
        if isinstance(segment, str):
            return self.session.encode(segment)
        return [int(i) for i in segment]

    def feed(self, ids: Sequence[int]) -> Branch:
        """Feed token ids after the current point. Returns ``self``."""
        ids = [int(i) for i in ids]
        if not ids:
            return self
        s = self.session
        cap = _step_capture(s.backend) if s.gen_layers else None
        with s._lock, torch.no_grad():
            try:
                if cap is not None:
                    cap.start(s.gen_layers)
                for start in range(0, len(ids), FEED_CHUNK):
                    part = ids[start:start + FEED_CHUNK]
                    o = s.backend._forward(part, self._past, self._pos)
                    self._past = o.past_key_values
                    self._pos += len(part)
                self._logits = o.logits[0, -1].float()
                if cap is not None:
                    self._last_resid = cap.snapshot()[0]
            finally:
                if cap is not None:
                    cap.stop()
        self.ids = self.ids + ids
        return self

    def feed_text(self, text: str) -> list[int]:
        """Tokenize ``text`` on its own and feed it. Returns the ids fed."""
        ids = self.session.encode(text)
        self.feed(ids)
        return ids

    def fork(self) -> Branch:
        """An independent copy of this branch."""
        return Branch(self.session, copy.deepcopy(self._past), self._pos,
                      self._logits.clone(), list(self.ids),
                      None if self._last_resid is None else self._last_resid.clone())

    def score_probs(self, forced: Sequence[str | Sequence[int]] = ()) -> dict[int, float]:
        """Raw score-token probabilities of the next token after ``forced``.

        Each element of ``forced`` (text or token ids) is fed in its own
        forward call on a copy of the cache; the branch does not move. With
        no ``forced`` it is the distribution at the branch's current point.
        """
        s = self.session
        segments = [self._as_ids(seg) for seg in forced]
        if any(not seg for seg in segments):
            raise ValueError("empty forced segment")
        with s._lock, torch.no_grad():
            logits = self._logits
            if segments:
                past = copy.deepcopy(self._past)
                pos = self._pos
                for seg in segments:
                    o = s.backend._forward(seg, past, pos)
                    past = o.past_key_values
                    pos += len(seg)
                logits = o.logits[0, -1]
                del past
            return s.backend._score_probs(logits, s.score_ids)

    def expected(self, forced: Sequence[str | Sequence[int]] = ()
                 ) -> tuple[float | None, dict[str, float] | None, dict[str, Any]]:
        """E at this point: ``core.readouts.expected_score`` of
        :meth:`score_probs`. Returns ``(E, normalised_probs, info)``."""
        return expected_score(self.score_probs(forced))

    def generate(self, *, max_new_tokens: int | None = None,
                 temperature: float | None = None, seed: int | None = None,
                 gen_positions: Sequence[str] = GENERATION_POSITIONS) -> Continuation:
        """Generate from this point on a copy of the cache.

        ``temperature=None`` is greedy. Otherwise ``seed`` is required and the
        next token is drawn from ``softmax(logits / temperature)``.
        """
        s = self.session
        backend = s.backend
        budget = s.gen.max_new_tokens if max_new_tokens is None else max_new_tokens
        if budget < 1:
            raise ValueError("max_new_tokens must be positive")
        unknown = [p for p in gen_positions if p not in GENERATION_POSITIONS]
        if unknown:
            raise ValueError(f"unknown generation positions {unknown}")
        generator = None
        if temperature is not None:
            if not temperature > 0:
                raise ValueError("temperature must be positive (None is greedy)")
            if seed is None:
                raise ValueError("sampling needs a seed")
        cap = _step_capture(backend) if s.gen_layers else None

        t0 = time.time()
        new_ids: list[int] = []
        step_probs: list[dict[int, float]] = []
        step_resid: list[torch.Tensor] = []
        with s._lock, torch.no_grad():
            past = copy.deepcopy(self._past)
            logits = self._logits
            pos = self._pos
            if temperature is not None:
                generator = torch.Generator(device=logits.device).manual_seed(int(seed))
            try:
                if cap is not None:
                    cap.start(s.gen_layers)
                for _ in range(budget):
                    step_probs.append(backend._score_probs(logits, s.score_ids))
                    if temperature is None:
                        nxt = int(logits.argmax())
                    else:
                        probs = torch.softmax(logits / temperature, dim=-1)
                        nxt = int(torch.multinomial(probs, 1, generator=generator))
                    new_ids.append(nxt)
                    if nxt in backend.stop_ids:
                        break
                    o = backend._forward([nxt], past, pos)
                    past = o.past_key_values
                    logits = o.logits[0, -1].float()
                    pos += 1
                    if cap is not None:
                        step_resid.append(cap.snapshot()[0])
            finally:
                if cap is not None:
                    cap.stop()
            del past

        return self._finish(new_ids, step_probs, step_resid, temperature=temperature,
                            seed=seed, budget=budget, seconds=time.time() - t0,
                            gen_positions=gen_positions, batch=None)

    def generate_batch(self, seeds: Sequence[int], *, temperature: float,
                       max_new_tokens: int | None = None,
                       gen_positions: Sequence[str] = GENERATION_POSITIONS,
                       fast_decode: bool = False) -> list[Continuation]:
        """Sample ``len(seeds)`` continuations of this branch in one batch.

        Row i draws from ``softmax(logits / temperature)`` with its own
        ``torch.Generator`` seeded ``seeds[i]``. A finished row keeps being
        fed its stop token until every row has stopped; nothing after a
        row's stop token is used.

        ``fast_decode`` turns on ``_chunked_attention.FAST_DECODE`` for the
        decode steps of this call (chunked_eager attention only): the same
        products in a different arrangement, several times faster on long
        prompts, not bitwise the same. It is recorded in ``meta["batch"]``.
        """
        s = self.session
        backend = s.backend
        budget = s.gen.max_new_tokens if max_new_tokens is None else max_new_tokens
        seeds = [int(x) for x in seeds]
        n = len(seeds)
        if n < 1 or len(set(seeds)) != n:
            raise ValueError("seeds must be distinct and non-empty")
        if not temperature > 0:
            raise ValueError("temperature must be positive")
        if budget < 1:
            raise ValueError("max_new_tokens must be positive")
        unknown = [p for p in gen_positions if p not in GENERATION_POSITIONS]
        if unknown:
            raise ValueError(f"unknown generation positions {unknown}")
        cap = _step_capture(backend) if s.gen_layers else None
        score_values = list(s.score_ids)
        t0 = time.time()
        rows_ids: list[list[int]] = [[] for _ in range(n)]
        alive = [True] * n
        probs_steps: list[torch.Tensor] = []   # [n, n_scores] per step
        resid_steps: list[torch.Tensor] = []   # [n, n_layers, d] per fed step
        with s._lock, torch.no_grad():
            past = copy.deepcopy(self._past)
            past.batch_repeat_interleave(n)
            logits = self._logits[None].repeat(n, 1)
            device = logits.device
            score_index = torch.tensor([s.score_ids[v] for v in score_values], device=device)
            generators = [torch.Generator(device=device).manual_seed(x) for x in seeds]
            pos = self._pos
            fast_before = _ca.FAST_DECODE
            try:
                _ca.FAST_DECODE = bool(fast_decode)
                if cap is not None:
                    cap.start(s.gen_layers)
                for _ in range(budget):
                    probs = torch.softmax(logits, dim=-1)
                    probs_steps.append(probs[:, score_index])
                    sample_probs = torch.softmax(logits / temperature, dim=-1)
                    nxt = []
                    for i in range(n):
                        if not alive[i]:
                            nxt.append(rows_ids[i][-1])
                            continue
                        tok_id = int(torch.multinomial(sample_probs[i], 1,
                                                       generator=generators[i]))
                        rows_ids[i].append(tok_id)
                        nxt.append(tok_id)
                        if tok_id in backend.stop_ids:
                            alive[i] = False
                    if not any(alive):
                        break
                    o = backend._forward_rows(torch.tensor(nxt, device=device)[:, None], past, pos)
                    past = o.past_key_values
                    logits = o.logits[:, -1].float()
                    pos += 1
                    if cap is not None:
                        resid_steps.append(cap.snapshot())
            finally:
                _ca.FAST_DECODE = fast_before
                if cap is not None:
                    cap.stop()
            del past
            probs_cpu = torch.stack(probs_steps, dim=1).double().cpu()  # [n, steps, n_scores]
        seconds = time.time() - t0
        out = []
        for i in range(n):
            m = len(rows_ids[i])
            step_probs = [{v: float(probs_cpu[i, k, j]) for j, v in enumerate(score_values)}
                          for k in range(m)]
            fed = m - 1 if rows_ids[i][-1] in backend.stop_ids else min(m, len(resid_steps))
            step_resid = [resid_steps[k][i] for k in range(min(fed, len(resid_steps)))]
            out.append(self._finish(rows_ids[i], step_probs, step_resid,
                                    temperature=temperature, seed=seeds[i], budget=budget,
                                    seconds=seconds, gen_positions=gen_positions,
                                    batch={"size": n, "row": i, "seeds": seeds,
                                           "fast_decode": bool(fast_decode)}))
        return out

    def _finish(self, new_ids: list[int], step_probs: list[dict[int, float]],
                step_resid: list[torch.Tensor], *, temperature: float | None,
                seed: int | None, budget: int, seconds: float,
                gen_positions: Sequence[str], batch: dict[str, Any] | None) -> Continuation:
        """Parse one generated row and locate its positions and residuals."""
        s = self.session
        backend, tok, cfg = s.backend, s.backend.tokenizer, s.backend.config
        n_prefix = len(self.ids)
        ids = self.ids + new_ids
        text = tok.decode(ids, skip_special_tokens=False)
        final_text, reasoning, split_info = split_output(text, cfg.output_format)
        lo, hi = min(s.gen.score_values), max(s.gen.score_values)
        integer, parse_info = parse_integer(final_text, lo, hi)
        stopped = bool(new_ids) and new_ids[-1] in backend.stop_ids
        meta: dict[str, Any] = {
            **split_info,
            "integer_parse": parse_info,
            "temperature": temperature, "seed": seed,
            "sampler": "greedy argmax" if temperature is None
            else "multinomial(softmax(logits / temperature)), torch.Generator(seed)",
            "max_new_tokens": budget, "n_prefix_tokens": n_prefix,
            "n_generated": len(new_ids),
            "hit_max_new_tokens": not stopped and len(new_ids) >= budget,
            "stopped_on": tok.decode([new_ids[-1]]) if stopped else None,
            "generation_seconds": seconds, "batch": batch,
            "gen_layers": list(s.gen_layers),
        }

        digit_char = digit_raw = None
        if integer is not None:
            digit_char = split_info["final_offset"] + parse_info["match_span"][0]
            digit_raw = parse_info["raw"]
        harmony: dict[str, Any] = {}
        if cfg.output_format == "harmony":
            harmony = {
                "analysis_mark": HARMONY_ANALYSIS, "final_mark": HARMONY_FINAL,
                "end_token_id": _special_id(tok, "<|end|>"),
                "message_token_id": _special_id(tok, "<|message|>"),
            }
        located = locate_generation_positions(
            tok, ids, text, digit_char=digit_char, digit_raw=digit_raw, **harmony)

        # distribution of the step that emitted the parsed digit
        post_probs: dict[int, float] | None = None
        pre = located["pre_score"]
        if integer is None:
            meta["post_reason"] = "no parsed score: " + str(parse_info["reason"])
        elif pre["digit_gen_index"] is None or not pre["clean"]:
            meta["post_reason"] = pre["reason"]
        elif pre["digit_gen_index"] < n_prefix:
            meta["post_reason"] = "the score digit was fed to the branch, not generated"
        else:
            post_probs = step_probs[pre["digit_gen_index"] - n_prefix]
        expected_post, probs_post, post_info = expected_score(post_probs)
        meta["expected_post_info"] = post_info

        residuals: dict[tuple[int, str], np.ndarray] = {}
        dtype = np.dtype(cfg.residual_dtype)
        for name in gen_positions:
            info = located[name]
            g = info["gen_index"]
            info["residual_reason"] = None
            if not s.gen_layers:
                info["residual_reason"] = "gen_layers is empty"
                continue
            if g is None:
                info["residual_reason"] = info["reason"]
                continue
            if g >= n_prefix:
                k = g - n_prefix
                rows = step_resid[k] if k < len(step_resid) else None
                why = "the token was the last one generated and was never fed"
            elif g == n_prefix - 1:
                rows = self._last_resid
                why = "no residual was kept for the last fed token"
            else:
                rows = None
                why = "the token was fed before the last fed token; its residual is not kept"
            if rows is None:
                info["residual_reason"] = why
                continue
            arr = rows.float().cpu().numpy()
            if not np.all(np.isfinite(arr)):
                raise RuntimeError(f"non-finite residual at generation position {name}")
            for j, layer in enumerate(s.gen_layers):
                residuals[(layer, name)] = arr[j].astype(dtype)
        meta["token_index"] = {
            name: None if located[name]["gen_index"] is None
            else s.n_prompt + located[name]["gen_index"] for name in gen_positions}
        return Continuation(
            assistant_ids=ids, n_prefix=n_prefix, completion=text, final_text=final_text,
            reasoning=reasoning, integer=integer, expected_post=expected_post,
            score_token_probs_post=probs_post,
            gen_positions={name: located[name] for name in gen_positions},
            residuals=residuals, meta=meta)


def _special_id(tokenizer: Any, token: str) -> int:
    ids = tokenizer.encode(token, add_special_tokens=False)
    if len(ids) != 1:
        raise ValueError(f"{token!r} is not a single token in this tokenizer")
    return int(ids[0])
