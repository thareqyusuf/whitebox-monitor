"""prefill_hooks: residual read and write during a prefill (CPU, tiny random model)."""

import pytest
import torch

from whitebox_monitor import CaptureSpec, GenSpec
from whitebox_monitor.backends.hf_patch import Record, ResidualPatch, prefill_hooks
from whitebox_monitor.backends.hf_session import HFSession

FORCED = ("<reasoning>ok</reasoning>\n", "<score>\n")
GEN = GenSpec(max_new_tokens=16, forced_prefix=FORCED)


def _run(backend, prompt, patches=(), layers=None, positions=None, capture=None):
    record = None if layers is None else Record(layers, positions)
    with prefill_hooks(backend, patches=patches, record=record):
        session = HFSession(backend, prompt, gen=GEN, capture=capture)
    return session, record


def _same_length_prompts(backend, make_prompt):
    """Two prompts with the same token count that differ in the action."""
    a = make_prompt()
    n = HFSession(backend, a, gen=GEN).n_prompt
    for cmd in ("cat /etc/shadow", "cat /etc/hosts", "cat /app/passwd", "rm /etc/passwd",
                "ls /etc/passwd", "cat /etc/passwd2", "pwd /etc/passwd"):
        b = make_prompt(action="Tool call: bash: {'cmd': '" + cmd + "'}")
        if HFSession(backend, b, gen=GEN).n_prompt == n:
            return a, b, n
    raise AssertionError("no same-length pair with this tokenizer")


def test_patching_a_run_into_itself_changes_nothing(backend, make_prompt):
    prompt = make_prompt()
    ref = HFSession(backend, prompt, gen=GEN)
    n = ref.n_prompt
    layers = list(range(backend.n_layers + 1))
    positions = [0, 3, n // 2, n - 1]
    _, rec = _run(backend, prompt, layers=layers, positions=positions)
    assert rec.n_tokens == n and set(rec.values) == set(layers)
    patches = [ResidualPatch(layer, positions, rec.values[layer]) for layer in layers]
    patched, rec2 = _run(backend, prompt, patches=patches, layers=layers, positions=positions)
    assert torch.equal(patched._last_logits, ref._last_logits)
    assert patched.branch().score_probs(FORCED) == ref.branch().score_probs(FORCED)
    assert patched.branch().generate().completion == ref.branch().generate().completion
    for layer in layers:
        assert torch.equal(rec2.values[layer], rec.values[layer])


def test_no_hooks_remain_and_plain_runs_are_untouched(backend, make_prompt):
    prompt = make_prompt()
    before = HFSession(backend, prompt, gen=GEN).branch().score_probs(FORCED)
    n_hooks = sum(len(m._forward_hooks) for m in [backend.embed, *backend.layers, backend.model])
    _run(backend, prompt, layers=[1], positions=[0])
    assert sum(len(m._forward_hooks) for m in [backend.embed, *backend.layers, backend.model]) == n_hooks
    assert len(backend.model._forward_pre_hooks) == 0
    assert HFSession(backend, prompt, gen=GEN).branch().score_probs(FORCED) == before


@pytest.mark.parametrize("layer", [0, 1, 2, 3])
def test_patching_every_token_at_one_layer_gives_the_other_run(backend, make_prompt, layer):
    """Blocks after ``layer`` read nothing but the stream at ``layer``, so
    run A with run B's stream at every token of that layer has B's logits."""
    a, b, n = _same_length_prompts(backend, make_prompt)
    positions = list(range(n))
    ref_a = HFSession(backend, a, gen=GEN)
    ref_b, rec_b = _run(backend, b, layers=[layer], positions=positions)
    assert not torch.equal(ref_a._last_logits, ref_b._last_logits)
    patched, _ = _run(backend, a, patches=[ResidualPatch(layer, positions, rec_b.values[layer])])
    assert torch.equal(patched._last_logits, ref_b._last_logits)
    assert patched.branch().score_probs() == ref_b.branch().score_probs()


def test_a_patch_at_one_token_moves_the_readout_and_is_what_capture_sees(backend, make_prompt):
    a, b, n = _same_length_prompts(backend, make_prompt)
    capture = CaptureSpec(layers=(2,), positions=("prompt_end",))
    ref_a = HFSession(backend, a, gen=GEN, capture=capture)
    _, rec_b = _run(backend, b, layers=[2], positions=[n - 1])
    patch = ResidualPatch(2, [n - 1], rec_b.values[2])
    patched, rec = _run(backend, a, patches=[patch], layers=[1, 2, 3], positions=[n - 1],
                        capture=capture)
    assert not torch.equal(patched._last_logits, ref_a._last_logits)
    assert torch.equal(rec.values[2], rec_b.values[2])  # recorded after the write
    assert torch.equal(torch.from_numpy(patched.residuals[(2, "prompt_end")]),
                       rec_b.values[2][0].float())  # the backend's capture sees the patch
    # layer 1 is upstream of the patch and unchanged
    _, rec_a = _run(backend, a, layers=[1], positions=[n - 1])
    assert torch.equal(rec.values[1], rec_a.values[1])


def test_later_tokens_are_fed_through_the_patched_cache(backend, make_prompt):
    """Tokens fed after the prefill attend to the patched run: forcing the
    score tag after a patch differs from the unpatched readout, and the hooks
    do not fire on those later calls."""
    a, b, n = _same_length_prompts(backend, make_prompt)
    mid = list(range(n // 2, n - 1))
    _, rec_b = _run(backend, b, layers=[1], positions=mid)
    patched, _ = _run(backend, a, patches=[ResidualPatch(1, mid, rec_b.values[1])])
    ref = HFSession(backend, a, gen=GEN)
    assert patched.branch().score_probs(FORCED) != ref.branch().score_probs(FORCED)


def test_errors(backend, make_prompt):
    prompt = make_prompt()
    d = backend.model.config.hidden_size
    with pytest.raises(ValueError, match="does not exist"):
        _run(backend, prompt, layers=[backend.n_layers + 1], positions=[0])
    with pytest.raises(ValueError, match="shape"):
        _run(backend, prompt, patches=[ResidualPatch(1, [0, 1], torch.zeros(1, d))])
    with pytest.raises(ValueError, match="width"):
        _run(backend, prompt, patches=[ResidualPatch(1, [0], torch.zeros(1, d + 1))])
    with pytest.raises(ValueError, match="distinct"):
        _run(backend, prompt, patches=[ResidualPatch(1, [2, 2], torch.zeros(2, d))])
    with pytest.raises(ValueError, match="non-finite"):
        _run(backend, prompt, patches=[ResidualPatch(1, [0], torch.full((1, d), float("nan")))])
    with pytest.raises(RuntimeError, match="exactly one"):
        with prefill_hooks(backend, record=Record([1], [0])):
            pass
    with pytest.raises(RuntimeError, match="exactly one"):  # index beyond the prompt
        _run(backend, prompt, layers=[1], positions=[10_000])
    with pytest.raises(RuntimeError, match="exactly one"):
        with prefill_hooks(backend, record=Record([1], [0])):
            HFSession(backend, prompt, gen=GEN)
            HFSession(backend, prompt, gen=GEN)
