"""Write and read residuals at chosen prompt tokens during a prefill.

``HFHooksBackend`` and ``HFSession`` read residuals at named positions.
Activation patching needs two more things: reading the stream at arbitrary
token indices without a change of dtype, and overwriting it at chosen
(layer, token) sites while the prompt is prefilled. Both are done here with
forward hooks that exist only inside :func:`prefill_hooks`.

    with prefill_hooks(backend, record=Record(layers, indices)) as rec:
        session_a = HFSession(backend, prompt_a, gen=gen)
    patch = ResidualPatch(layer=12, positions=indices, values=rec.values[12])
    with prefill_hooks(backend, patches=[patch]):
        session_b = HFSession(backend, prompt_b, gen=gen)

Rules:

- Layer index 0 is the embedding output and ``i`` the output of block
  ``i - 1``, as everywhere in the harness. A patch at layer ``i`` replaces
  what block ``i`` and every later block read at those tokens, in the same
  forward pass, so the cache the session keeps is the patched run's.
- Values are cast to the stream's dtype and device. Recorded values are in
  the stream's dtype (no float16 round trip), on the CPU. A value recorded
  from a run and patched into the same run at the same site therefore
  leaves the run unchanged bit for bit.
- The hooks act on a forward call only if it is a full prefill: batch 1, no
  cache passed, and at least ``max(index) + 1`` tokens. Inside the context
  exactly one such call must happen, or leaving the context raises.
- The hooks are prepended, so the backend's own capture of named positions
  sees the patched stream.
- With several patches at one layer, later ones in the list overwrite
  earlier ones where they overlap.

This module is plumbing. Which sites to patch from which run, and what the
result means, is the experiment's business.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import torch

from .hf_hooks import HFHooksBackend


@dataclass(frozen=True)
class ResidualPatch:
    """Overwrite the stream at ``layer`` and token indices ``positions`` with
    ``values`` ``[len(positions), d_model]``."""

    layer: int
    positions: Sequence[int]
    values: torch.Tensor


@dataclass
class Record:
    """Read the stream at ``layers`` and token indices ``positions``. After
    the context: ``values[layer]`` is ``[len(positions), d_model]``."""

    layers: Sequence[int]
    positions: Sequence[int]
    values: dict[int, torch.Tensor] = field(default_factory=dict)
    n_tokens: int | None = None
    dtype: str | None = None


def _check(backend: HFHooksBackend, patches: Sequence[ResidualPatch],
           record: Record | None) -> None:
    for layer in [p.layer for p in patches] + (list(record.layers) if record else []):
        if not 0 <= layer <= backend.n_layers:
            raise ValueError(f"layer {layer} does not exist (valid: 0..{backend.n_layers})")
    for p in patches:
        pos = list(p.positions)
        if not pos or min(pos) < 0 or len(set(pos)) != len(pos):
            raise ValueError("patch positions must be distinct non-negative token indices")
        if p.values.dim() != 2 or p.values.shape[0] != len(pos):
            raise ValueError(f"patch values have shape {tuple(p.values.shape)}, "
                             f"expected [{len(pos)}, d_model]")
        if not torch.isfinite(p.values.float()).all():
            raise ValueError(f"non-finite patch values at layer {p.layer}")
    if record is not None:
        pos = list(record.positions)
        if not pos or min(pos) < 0:
            raise ValueError("record positions must be non-negative token indices")
        if len(set(record.layers)) != len(list(record.layers)):
            raise ValueError("duplicate layers in record")


@contextmanager
def prefill_hooks(backend: HFHooksBackend, *, patches: Sequence[ResidualPatch] = (),
                  record: Record | None = None) -> Iterator[Record | None]:
    """Apply ``patches`` to, and fill ``record`` from, the one prefill pass
    run inside the context."""
    _check(backend, patches, record)
    by_layer: dict[int, list[ResidualPatch]] = {}
    for p in patches:
        by_layer.setdefault(p.layer, []).append(p)
    want = set(record.layers) if record else set()
    need = 1 + max([max(p.positions) for p in patches]
                   + ([max(record.positions)] if record else []), default=-1)
    fired: dict[int, int] = {}
    if record is not None:
        record.values = {}

    def hook(i: int):
        def fn(module: Any, args: Any, kwargs: Any, output: Any) -> None:
            out = output[0] if isinstance(output, (tuple, list)) else output
            if out.dim() != 3 or out.shape[0] != 1 or state["n"] is None:
                return
            if out.shape[1] != state["n"]:
                return
            fired[i] = fired.get(i, 0) + 1
            for p in by_layer.get(i, ()):
                if out.shape[2] != p.values.shape[1]:
                    raise ValueError(f"patch values have width {p.values.shape[1]}, "
                                     f"the stream has {out.shape[2]}")
                idx = torch.as_tensor(list(p.positions), device=out.device)
                out[0, idx, :] = p.values.to(device=out.device, dtype=out.dtype)
            if i in want:
                idx = torch.as_tensor(list(record.positions), device=out.device)
                record.values[i] = out[0, idx, :].detach().cpu().clone()
                record.n_tokens = int(out.shape[1])
                record.dtype = str(out.dtype)
        return fn

    # The decoder blocks are not told whether a cache was passed, so the model's
    # own forward is watched: it sets the prefill length for this call, or None.
    state: dict[str, int | None] = {"n": None}

    def model_pre(module: Any, args: Any, kwargs: Any) -> None:
        ids = kwargs.get("input_ids", args[0] if args else None)
        full = (kwargs.get("past_key_values") is None and ids is not None
                and ids.dim() == 2 and ids.shape[0] == 1 and ids.shape[1] >= need)
        state["n"] = int(ids.shape[1]) if full else None

    def model_post(module: Any, args: Any, output: Any) -> None:
        state["n"] = None

    layers = sorted(set(by_layer) | want)
    modules = [backend.embed, *backend.layers]
    handles = [backend.model.register_forward_pre_hook(model_pre, with_kwargs=True),
               backend.model.register_forward_hook(model_post)]
    handles += [modules[i].register_forward_hook(hook(i), with_kwargs=True, prepend=True)
                for i in layers]
    try:
        yield record
        bad = {i: fired.get(i, 0) for i in layers if fired.get(i, 0) != 1}
        if bad:
            raise RuntimeError(f"hooks at layers {sorted(bad)} fired {bad} times; exactly one "
                               "full prefill must run inside prefill_hooks")
    finally:
        for h in handles:
            h.remove()
