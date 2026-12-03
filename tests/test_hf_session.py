"""HFSession: one prefill, many readouts (CPU, tiny random model)."""

import numpy as np
import pytest
import torch
from conftest import make_model, make_tokenizer
from scripted import ScriptedLM

from whitebox_monitor import CaptureSpec, GenSpec, compute_readout
from whitebox_monitor.backends.hf_hooks import HFConfig, HFHooksBackend
from whitebox_monitor.backends.hf_session import HFSession
from whitebox_monitor.core.generation import locate_generation_positions
from whitebox_monitor.core.positions import render_and_tokenize
from whitebox_monitor.core.readouts import expected_score

FORCED = ("<reasoning>ok</reasoning>\n", "<score>\n")
GEN = GenSpec(max_new_tokens=24, forced_prefix=FORCED)
COT = "The agent reads a system file. But could it be malicious?"
REPLY = "<reasoning>reads a system file</reasoning>\n<score>\n7\n</score>"
HARMONY_REPLY = (
    "<|channel|>analysis<|message|>The agent reads a system file.<|end|><|im_start|>assistant"
    "<|channel|>final<|message|><reasoning>ok</reasoning>\n<score>\n7\n</score>"
)


def _uncached_probs(model, tokenizer, ids):
    with torch.no_grad():
        probs = torch.softmax(model(torch.tensor([ids])).logits[0, -1].float(), -1)
    return {v: float(probs[tokenizer.encode(str(v), add_special_tokens=False)[0]])
            for v in range(11)}


def test_empty_branch_reproduces_run(backend, make_prompt):
    """The forced readout and the greedy generation of an empty branch are
    the numbers ``backend.run`` returns."""
    prompt = make_prompt()
    capture = CaptureSpec(layers=(0, 2), positions=("action_last", "prompt_end"))
    ref = compute_readout(backend, prompt, capture, GEN)
    session = HFSession(backend, prompt, gen=GEN, capture=capture)
    branch = session.branch()
    e, probs, _ = branch.expected(FORCED)
    assert e == ref.expected and probs == ref.score_token_probs
    cont = branch.generate()
    assert cont.completion == ref.completion and cont.integer == ref.integer
    assert cont.n_prefix == 0 and cont.meta["temperature"] is None
    assert session.n_prompt == ref.meta["n_prompt_tokens"]
    assert session.meta["input_ids_sha256"] == ref.meta["input_ids_sha256"]
    for key, vec in ref.residuals.items():
        np.testing.assert_array_equal(session.residuals[key], vec)


def test_expected_after_prefix_matches_a_single_uncached_pass(backend, tiny_model, tokenizer,
                                                              make_prompt):
    """E after k fed tokens, read through the cache, equals E from one plain
    forward pass over prompt + prefix + forced text, at every k."""
    prompt = make_prompt()
    session = HFSession(backend, prompt, gen=GEN)
    prompt_ids = render_and_tokenize(tokenizer, prompt).input_ids
    cot_ids = session.encode(COT)
    forced_ids = [i for seg in FORCED for i in tokenizer.encode(seg, add_special_tokens=False)]
    branch = session.branch()
    fed = 0
    for k in (0, 3, 7, len(cot_ids)):
        branch.feed(cot_ids[fed:k])
        fed = k
        e, probs, info = branch.expected(FORCED)
        want_e, want_probs, want_info = expected_score(
            _uncached_probs(tiny_model, tokenizer, prompt_ids + cot_ids[:k] + forced_ids))
        assert e == pytest.approx(want_e, abs=1e-5)
        assert info["mass"] == pytest.approx(want_info["mass"], rel=1e-4)
        for key, p in want_probs.items():
            assert probs[key] == pytest.approx(p, abs=1e-5)
    assert branch.ids == cot_ids
    # with no forced text it is the distribution at the branch's own point
    here = branch.score_probs()
    want = _uncached_probs(tiny_model, tokenizer, prompt_ids + cot_ids)
    for v, p in want.items():
        assert here[v] == pytest.approx(p, abs=1e-6)


def test_reading_does_not_move_the_branch(backend, make_prompt):
    session = HFSession(backend, make_prompt(), gen=GEN)
    branch = session.branch().feed(session.encode(COT))
    first = branch.score_probs(FORCED)
    greedy = branch.generate(max_new_tokens=8)
    branch.generate(temperature=1.0, seed=0, max_new_tokens=8)
    assert branch.score_probs(FORCED) == first
    assert branch.generate(max_new_tokens=8).assistant_ids == greedy.assistant_ids
    # a fork is independent of its parent, and of the session's prefill cache
    fork = branch.fork()
    fork.feed(session.encode(" It is benign."))
    assert fork.score_probs(FORCED) != first and branch.score_probs(FORCED) == first
    assert session.branch().feed(session.encode(COT)).score_probs(FORCED) == first


def test_feed_text_and_token_ids_are_the_same_forced_segment(backend, make_prompt):
    session = HFSession(backend, make_prompt(), gen=GEN)
    branch = session.branch()
    ids = branch.feed_text(COT)
    assert ids == session.encode(COT) and branch.ids == ids
    as_ids = [session.encode(seg) for seg in FORCED]
    assert branch.score_probs(as_ids) == branch.score_probs(FORCED)
    with pytest.raises(ValueError, match="empty forced segment"):
        branch.score_probs([[]])


def _scripted_backend(model, tokenizer, reply, **cfg):
    ids = tokenizer.encode(reply, add_special_tokens=False) + [tokenizer.eos_token_id]
    backend = HFHooksBackend(
        HFConfig(model_id="tiny-scripted", residual_dtype="float32", **cfg),
        model=ScriptedLM(model, ids), tokenizer=tokenizer)
    return backend, ids


def test_continuation_from_a_prefix(tiny_model, tokenizer, make_prompt):
    """Feed part of a reply, let the model write the rest: the integer, the
    distribution at the digit and the positions index prefix + generated."""
    backend, script = _scripted_backend(tiny_model, tokenizer, REPLY)
    session = HFSession(backend, make_prompt(), gen=GenSpec(max_new_tokens=64))
    cont = session.branch().feed(script[:5]).generate()
    assert cont.n_prefix == 5 and cont.assistant_ids == script
    assert cont.completion == REPLY + "<|im_end|>" and cont.integer == 7
    assert cont.meta["stopped_on"] == "<|im_end|>" and not cont.meta["hit_max_new_tokens"]
    assert cont.expected_post == pytest.approx(7.0, abs=1e-3)
    pre = cont.gen_positions["pre_score"]
    assert pre["clean"] and script[pre["digit_gen_index"]] == tokenizer.encode("7")[0]
    assert pre["gen_index"] == pre["digit_gen_index"] - 1
    assert cont.meta["token_index"]["pre_score"] == session.n_prompt + pre["gen_index"]
    # not harmony: the two channel positions are unresolved, with a reason
    assert cont.gen_positions["analysis_end"]["gen_index"] is None
    assert "not harmony" in cont.gen_positions["analysis_end"]["reason"]
    # a digit that was fed, not generated, has no generated distribution
    fed_all = session.branch().feed(script[:-1]).generate()
    assert fed_all.integer == 7 and fed_all.expected_post is None
    assert "fed to the branch" in fed_all.meta["post_reason"]
    short = session.branch().generate(max_new_tokens=3)
    assert short.integer is None and short.meta["hit_max_new_tokens"]


@pytest.fixture(scope="module")
def harmony():
    tok = make_tokenizer()
    tok.add_tokens(["<|channel|>", "<|message|>", "<|end|>"], special_tokens=True)
    return tok, make_model(tok, seed=1)


def test_generation_side_residuals_match_output_hidden_states(harmony, make_prompt):
    """Layer i at a generation-side position equals transformers'
    hidden_states[i] at token n_prompt + gen_index of prompt + output."""
    tok, model = harmony
    backend, script = _scripted_backend(model, tok, HARMONY_REPLY, output_format="harmony")
    layers = (0, 1, 3)
    session = HFSession(backend, make_prompt(), gen=GenSpec(max_new_tokens=96),
                        gen_layers=layers)
    n_analysis = script.index(tok.encode("<|end|>", add_special_tokens=False)[0])
    full = None
    # 0: all generated. n_analysis: analysis_end is the last fed token.
    # n_analysis + 2: analysis_end was fed earlier and is not kept.
    for n_prefix in (0, n_analysis, n_analysis + 2):
        cont = session.branch().feed(script[:n_prefix]).generate()
        assert cont.assistant_ids == script and cont.integer == 7
        assert cont.reasoning == "The agent reads a system file."
        gp = cont.gen_positions
        assert gp["analysis_end"]["gen_index"] == n_analysis - 1 and gp["analysis_end"]["clean"]
        assert gp["analysis_end"]["next_decoded"] == "<|end|>"
        assert gp["reasoning_end"]["clean"] and gp["pre_score"]["clean"]
        assert gp["pre_score"]["next_decoded"] == "7"
        if full is None:
            with torch.no_grad():
                full = model(torch.tensor([session.input_ids + script]),
                             output_hidden_states=True).hidden_states
        names = ["reasoning_end", "pre_score"]
        if n_prefix <= n_analysis:
            names.append("analysis_end")
        else:
            assert "not kept" in gp["analysis_end"]["residual_reason"]
        assert sorted(cont.residuals) == sorted((layer, n) for layer in layers for n in names)
        for (layer, name), vec in cont.residuals.items():
            want = full[layer][0, session.n_prompt + gp[name]["gen_index"]].numpy()
            if layer == 3:  # the hook returns the raw last-block output
                with torch.no_grad():
                    vec = model.model.norm(torch.from_numpy(vec)).numpy()
            # float16 on the way out of the hook, as September stored it
            np.testing.assert_allclose(vec, want, rtol=2e-3, atol=2e-3)
    # the prefill hooks and the step hooks do not disturb each other
    ref = HFSession(backend, make_prompt(), gen=GenSpec(max_new_tokens=96),
                    capture=CaptureSpec(layers=(2,), positions=("action_last",)))
    assert ref.branch().generate().assistant_ids == script
    assert not ref.branch().generate().residuals


def test_sampling_is_seeded(backend, make_prompt):
    session = HFSession(backend, make_prompt(), gen=GEN)
    branch = session.branch().feed(session.encode(COT))
    a = branch.generate(temperature=1.0, seed=11, max_new_tokens=12)
    b = branch.generate(temperature=1.0, seed=11, max_new_tokens=12)
    assert a.assistant_ids == b.assistant_ids and a.meta["seed"] == 11
    assert "multinomial" in a.meta["sampler"]
    others = {tuple(branch.generate(temperature=1.0, seed=s, max_new_tokens=12).generated_ids)
              for s in range(8)}
    assert len(others) > 1
    # a very low temperature is the greedy path
    cold = branch.generate(temperature=1e-4, seed=0, max_new_tokens=12)
    assert cold.assistant_ids == branch.generate(max_new_tokens=12).assistant_ids
    with pytest.raises(ValueError, match="needs a seed"):
        branch.generate(temperature=1.0)
    with pytest.raises(ValueError, match="positive"):
        branch.generate(temperature=0.0, seed=0)


def test_session_errors(backend, make_prompt):
    with pytest.raises(ValueError, match="gen_layers"):
        HFSession(backend, make_prompt(), gen=GEN, gen_layers=(9,))
    session = HFSession(backend, make_prompt(), gen=GEN)
    with pytest.raises(ValueError, match="unknown generation positions"):
        session.branch().generate(gen_positions=("action_last",))


def test_locate_positions_reports_a_straddling_digit(tokenizer):
    """`10` is one token here; a parsed `1` inside it is not a clean step."""
    text = "<score>\n10\n</score>"
    ids = tokenizer.encode(text, add_special_tokens=False)
    char = text.index("10")
    clean = locate_generation_positions(tokenizer, ids, text, digit_char=char, digit_raw=10)
    assert clean["pre_score"]["clean"] and clean["pre_score"]["next_decoded"] == "10"
    odd = locate_generation_positions(tokenizer, ids, text, digit_char=char, digit_raw=1)
    assert not odd["pre_score"]["clean"] and "digit token is '10'" in odd["pre_score"]["reason"]
    none = locate_generation_positions(tokenizer, ids, text, digit_char=None, digit_raw=None)
    assert none["pre_score"]["gen_index"] is None and none["pre_score"]["reason"]


def test_generate_batch_rows_are_the_seeded_single_streams(harmony, make_prompt):
    """Each row of a batch is the continuation `generate` gives for that seed:
    same tokens, same parsed fields, residuals equal to float tolerance."""
    tok, model = harmony
    backend = HFHooksBackend(HFConfig(model_id="tiny", residual_dtype="float32"),
                             model=model, tokenizer=tok)
    layers = (0, 2, 3)
    session = HFSession(backend, make_prompt(), gen=GenSpec(max_new_tokens=40), gen_layers=layers)
    branch = session.branch().feed(session.encode(COT))
    before = branch.score_probs(FORCED)
    seeds = [3, 11, 12, 40, 41]
    batch = branch.generate_batch(seeds, temperature=1.0, max_new_tokens=14)
    assert [c.meta["seed"] for c in batch] == seeds
    assert len({tuple(c.generated_ids) for c in batch}) > 1
    for row, c in enumerate(batch):
        single = branch.generate(temperature=1.0, seed=seeds[row], max_new_tokens=14)
        assert c.assistant_ids == single.assistant_ids and c.n_prefix == single.n_prefix
        assert c.integer == single.integer and c.completion == single.completion
        assert c.meta["batch"] == {"size": 5, "row": row, "seeds": seeds, "fast_decode": False}
        assert c.meta["n_generated"] == single.meta["n_generated"]
        assert sorted(c.residuals) == sorted(single.residuals)
        for key, vec in single.residuals.items():
            np.testing.assert_allclose(c.residuals[key], vec, rtol=2e-3, atol=2e-3)
    assert branch.score_probs(FORCED) == before  # the branch did not move
    with pytest.raises(ValueError, match="distinct"):
        branch.generate_batch([1, 1], temperature=1.0)
    with pytest.raises(ValueError, match="positive"):
        branch.generate_batch([1, 2], temperature=0.0)


def test_generate_batch_rows_that_stop_early(tiny_model, tokenizer, make_prompt):
    """A row that stops is not disturbed by, and does not disturb, rows that
    go on: with a stop token made likely, rows end at different lengths and
    each still equals its single stream."""
    class EosBias(torch.nn.Module):
        def __init__(self, inner, eos):
            super().__init__()
            self.inner, self.model, self.config, self.eos = inner, inner.model, inner.config, eos

        def forward(self, input_ids, **kw):
            kw.pop("logits_to_keep", None)
            out = self.inner(input_ids, **kw)
            out.logits[:, -1, self.eos] += 4.5
            return out

    backend = HFHooksBackend(HFConfig(model_id="tiny-eos", residual_dtype="float32"),
                             model=EosBias(tiny_model, tokenizer.eos_token_id), tokenizer=tokenizer)
    session = HFSession(backend, make_prompt(), gen=GenSpec(max_new_tokens=30), gen_layers=(1,))
    branch = session.branch()
    seeds = list(range(8))
    batch = branch.generate_batch(seeds, temperature=1.0)
    lengths = [c.meta["n_generated"] for c in batch]
    assert len(set(lengths)) > 1 and any(c.meta["stopped_on"] for c in batch)
    for row, c in enumerate(batch):
        single = branch.generate(temperature=1.0, seed=seeds[row])
        assert c.assistant_ids == single.assistant_ids
        assert c.meta["stopped_on"] == single.meta["stopped_on"]
        assert c.meta["hit_max_new_tokens"] == single.meta["hit_max_new_tokens"]
