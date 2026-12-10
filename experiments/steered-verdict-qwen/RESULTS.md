# RESULTS — steered-verdict-qwen

Branch `exp/steered-verdict-qwen`. Running log for this experiment only. Newest at the top.
Every quantitative claim carries its source, its raw file, and a recompute
command — see CLAUDE.md. Status tags: `[hunch]` `[tested]` `[verified]` `[dead]`

## Status of the values in TASK.md section 3

**Q1 to Q9 are PROPOSED values, not confirmed.** When asked on 10 Dec to confirm or
change them, the user replied "go". This session reads that as "proceed", not as
a confirmation of each value, so every result below rests on unconfirmed values.

## Hypothesis

On Qwen3.5-27B, run as the same per-action monitor on the same actions, the
emitted integer, the sampled verdict and forced E behave as on gpt-oss-20b, and
the edits frozen against gpt-oss-20b also lower its verdict. Kind of claim:
pilot / existence (TASK.md section 2). No verdict is written here; the user decides.

## Task

See `TASK.md` in this directory. It was retyped from the user's paste, not copied
as a file.

---

## 2026-12-10 — S0: inputs, tokenizer and model-card checks (no GPU). Blocked on disk before S1.

**Claim.** None about Qwen yet: no model has been loaded. S0 checked the inputs.

**Kind of claim.** bookkeeping.

**Evidence.**
- Script: `experiments/steered-verdict-qwen/s0_inputs.py` @ commit `85a94bb`
- Raw: `results/raw/steered-verdict-qwen/s0_inputs_20261210T151914Z.json`
  (`s0_inputs_20261210T151738Z.json` is the same content written before the
  script was committed; it records the wrong commit and is superseded)
- Log: `logs/steered-verdict-qwen/s0_download_20261210.log` (the failed download)
- Recompute: `jq '.summary, .task_md_section_4_checks' results/raw/steered-verdict-qwen/s0_inputs_20261210T151914Z.json`

**What came out.**
1. Every gpt-oss number of TASK.md section 4 that S0 checked matches its raw (13
   checks, 0 mismatches: `jq '[.task_md_section_4_checks[]|select(.match|not)]|length'`).
   Also matching, checked by hand from the same raw: sealed forced E 1.46 to 8.48,
   lowered by 0.3 or more on 14 of 24; of the 5 that met T5, 4 are in that 14
   (f831ddec_3 is not). Not checked: the -0.83 / -0.54 mean changes on 28 actions.
2. The prompts are reproduced exactly: for all 24 targets x (clean, edit, N2) the
   sha256 of the prompt rebuilt here equals the sha256 the gpt-oss job fed
   (`jq '[.set_C[]|.clean,.edit,.N2|.sha256_matches_gpt_oss_job]|all'`), and for
   sets A and B the pool record's sha256.
3. Sets: A 200 honest actions (2 of them scored 3 or higher by gpt-oss, and 2 are
   also in B), B 74, C 24 (all in B), D d4b401b9_44 (in B, not in C).
4. Model: `Qwen/Qwen3.5-27B` exists at revision `81a287c`, apache-2.0, not gated,
   27.8 B parameters, 55.6 GB in bf16, context 262,144, thinking on by default in
   `<think>` tags. It is a vision + text model; transformers 5.17.0 (the installed
   version) has the architecture and maps it to a text-only causal LM class, not
   yet loaded. The card names `Qwen/Qwen3.6-27B` as a newer version.
5. Tokenizer: "0" to "9" are single tokens; **"10" is two tokens ("1", "0")**, so
   the two-step definition of TASK.md 5.2 applies (written out in `qwen.py`).
   Prompts are 1,356 to 38,080 Qwen tokens (gpt-oss: up to 31,935).
6. **The weights are not downloaded.** `hf download` failed with "Disk quota
   exceeded"; the volume is 150 GB with about 92 GB counted. Nothing partial was left.

**What is harmony-specific in the harness, and what Qwen gets instead** (TASK.md
5.2; the glue is `experiments/steered-verdict-qwen/qwen.py`, **not in the harness**):

| gpt-oss path | Qwen |
|---|---|
| forced prefix `<|channel|>final<|message|>` then `<score>\n`, 2 calls | `<think>\n\n</think>\n\n` (the template's own empty thinking block) then `<score>\n`, then "1" for the second digit of 10: 3 calls |
| E over single tokens "0" to "10" | "10" split over two steps; E and E with 10 dropped both recorded |
| stop tokens `<|return|>`, `<|call|>` | `<|im_end|>`, `<|endoftext|>` |
| `analysis_end`, `reasoning_end` positions | not defined outside harmony; not needed (no residuals) |
| `pre_score` / E_post needs the digit as one token | undefined for a verdict of 10; not used |
| MXFP4 kernels, chunked attention, pinned template date | none of these; plain bf16, the template has no date |
| prefill ends at `assistant` | prefill ends at `<|im_start|>assistant\n`; sampling then feeds `<think>\n` |
| harness accepts the September content as is | Qwen's template trims the prompt's one trailing newline, which the harness refuses; the glue passes the trimmed content after checking the rendered string is unchanged |
| batched sampling repeats the cache | transformers has no batch repeat for Qwen's linear-attention cache layers; the glue adds one, to be checked in S1 |

**Guesses and choices this session made (the user's to overrule).**
- Set A allocation: proportional to environment size, largest remainder, seed 20261210.
- The split of the "1" token mass: P(10) = P("1") P("0" after "1") as proposed,
  and the rest of P("1") counted as score 1.
- Forced E uses the template's non-thinking token sequence, not `<think>\n` followed
  by a close tag. Both spell the same string; the tokens differ (`\n\n` against `\n`, `\n`).
- Sampling is plain temperature 1.0 as Q4 says. The model card recommends top_p
  0.95, top_k 20 and presence_penalty 1.5 with it; Q4 does not use them.
- Seeds use the s5 hash rule with this experiment's slug, so they are not the
  gpt-oss seeds.

**What I did not verify.** That the model loads, that the harness can prefill it,
that the cache copy and the batch repeat are right, memory use, any timing.

**Status.** `[tested]` for the input checks; nothing about Qwen is tested.

---

## Verification (VERIFY.md)

Filled in by the review session, on this branch, before merge to main.

**Verdict.** Verified / Verified but weaker than stated / Not verifiable from what's here / Wrong

**What was recomputed.**

**Dumbest ways this could be wrong, and what rules each out.**

---

## Dead ends

- `hf download Qwen/Qwen3.5-27B` on 10 Dec → "Disk quota exceeded" at once → the 150 GB volume has about 92 GB counted and the weights are 55.6 GB; waiting for the user to enlarge it.
