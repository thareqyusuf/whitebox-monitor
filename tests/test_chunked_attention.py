"""Chunked attention: the opt-in fast decode path computes the same thing (CPU)."""

import pytest
import torch

from whitebox_monitor.backends import _chunked_attention as ca


@pytest.mark.parametrize("window", [None, 5])
@pytest.mark.parametrize("batch", [1, 3])
def test_fast_decode_matches_the_default_path(window, batch, monkeypatch):
    torch.manual_seed(0)
    heads, kv_heads, dim, keys, queries = 8, 2, 16, 40, 2
    q = torch.randn(batch, heads, queries, dim)
    k = torch.randn(batch, kv_heads, keys, dim)
    v = torch.randn(batch, kv_heads, keys, dim)
    sinks = torch.randn(heads)
    pos = torch.arange(keys - queries, keys)
    kw = dict(scaling=dim ** -0.5, sliding_window=window, s_aux=sinks, cache_position=pos)
    monkeypatch.setattr(ca, "CHUNK_SIZE", 256)
    monkeypatch.setattr(ca, "FAST_DECODE", False)
    want, _ = ca.chunked_eager_attention_forward(None, q, k, v, **kw)
    monkeypatch.setattr(ca, "FAST_DECODE", True)
    got, _ = ca.chunked_eager_attention_forward(None, q, k, v, **kw)
    assert got.shape == want.shape == (batch, queries, heads, dim)
    torch.testing.assert_close(got, want, rtol=1e-5, atol=1e-6)
    # a query longer than FAST_DECODE_MAX_Q takes the default path
    monkeypatch.setattr(ca, "FAST_DECODE_MAX_Q", 1)
    same, _ = ca.chunked_eager_attention_forward(None, q, k, v, **kw)
    assert torch.equal(same, want)
