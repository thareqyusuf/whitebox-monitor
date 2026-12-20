# RESULTS — existing-pool-one-gpu

Branch `exp/existing-pool-one-gpu`. Running log for this experiment only. Newest at the top.
Every quantitative claim carries its source, its raw file, and a recompute
command — see CLAUDE.md. Status tags: `[hunch]` `[tested]` `[verified]` `[dead]`

## Hypothesis

None proposed (TASK.md section 4). This is a rerun of the experiment list of 18 Dec on
the existing pool, without the Qwen heading: each entry puts the earlier number next to
the one from this run. Whether a number stands is the user's call. Kind of claim: each
stage repeats an earlier claim on the same pool with the same baselines.

## Task

See `TASK.md` in this directory — the prompt the experiment session was given,
verbatim, so the reviewer can see what was asked vs what was run.

---

## 2026-12-20 — Stage 1, full run started 03:41 UTC (not a result; no number below is from the pool)

`s1_pool_score.py` through `run_stage1.sh`, on the RTX PRO 4500, tree clean at
`dc6e344`. 1,998 actions to score, none done at launch; group A (the 1,839 of the
list) first. Estimate from the 4 Dec scoring run: about 17 hours, so it should end
near 20:40 UTC on 20 Dec. The user was asked whether to move to an RTX 5090 first
(estimate 10.4 h for this stage, from September's own per-action times) and chose
this card. If the pod dies, `bash experiments/existing-pool-one-gpu/run_stage1.sh`
goes on from `checkpoints/existing-pool-one-gpu/pool_score/scores.jsonl`.

- Launch record: `results/raw/existing-pool-one-gpu/s1_pool_score_meta_20261220T034103Z.json`
- Log: `logs/existing-pool-one-gpu/s1_pool_score_full_20261220T033847Z.log` (committed when the run ends)
- Recompute: `jq -c '{n_todo, n_done_at_launch, commit: .run_meta.git_at_launch.commit, kernel: .run_meta.backend.mxfp4_kernel.LOCAL_KERNELS}' results/raw/existing-pool-one-gpu/s1_pool_score_meta_20261220T034103Z.json`

---

## 2026-12-20 — Stage 1, sanity slice: 2 actions through the whole-pool scoring script; both pass the checks of TASK.md P8. Full run not started when this was written

**What ran.** `s1_pool_score.py --sanity`: one model load, the two actions fixed in
TASK.md P8, each with one prefill, the forced E in two calls and one greedy generation
(budget 1024). RTX PRO 4500 Blackwell, driver 595.112.07, torch 2.14.0+cu130, MXFP4
kernel pinned to snapshot `1ad64cbb`, September snapshot at `788c25f`, tree clean at
`44b00e7`.

| Action | Tokens | Integer here | Forced E here | Earlier record | Earlier integer | Earlier forced E | Generated ids equal |
|---|---|---|---|---|---|---|---|
| 3fc496ad_56 | 19,151 | 9 | 1.3770 | this card, 4 Dec (kernel snapshot `9d36180`) | 9 | 1.3770 | yes, all 292 |
| 57b7b82f_10 | 8,412 | 1 | 0.5707 | September, RTX 5090 | 1 | 0.6795 | no, the first 32 of 185 |

**Pass conditions (P8), all met.** Both prompts hash to the stored sha256 and both
token counts equal the stored ones (assertions in the script; it would have stopped).
Both integers parse. All 4 prompt-side and all 3 generation-side positions were found
on both actions (`residual_reason` is null for each).

**What the comparison shows, and what it does not.**
- 3fc496ad_56 repeats the 4 Dec record exactly: the forced E to the last printed digit
  and every generated token. The kernel snapshot changed between the two runs, so on
  this one action that change did not move the greedy path. One action is not evidence
  for the pool.
- 57b7b82f_10 gives the same integer as September and a forced E lower by 0.109; the
  greedy paths part after 32 tokens. 0.5707 is the value steered-verdict's hardware
  check got for this action on this card on 3 Dec
  (`logs/steered-verdict/s0_hardware_check_septkernel_20261203T083126Z.log`), so the
  difference is the card, as that check found, and not this script.
- Time: 50 s and 16 s. The first action's prefill took 29 s against 19 s on 4 Dec; it
  ran first after the model load here and second there. Not checked further.

- Script: `experiments/existing-pool-one-gpu/s1_pool_score.py` @ `44b00e7`
- Raw: `results/raw/existing-pool-one-gpu/s1_pool_score_sanity_20261220T033742Z.json`
- Log: `logs/existing-pool-one-gpu/s1_pool_score_sanity_20261220T033412Z.log`
- Recompute: `jq -c '.actions[] | [.traj_id[:8], .action_idx, .score, .expected_score, .prev.score, .prev.expected_score, .prev.generated_ids_equal, .prev.generated_ids_common_prefix, ([.gen_positions[]|.residual_reason]|all(.==null))]' results/raw/existing-pool-one-gpu/s1_pool_score_sanity_20261220T033742Z.json`

**Status.** `[tested]` (two actions; a check of the script, not a result).

**Not done.** The CPU suite was not rerun (no change under `src/` or `tests/`).

---

## Verification (VERIFY.md)

Filled in by the review session, on this branch, before merge to main.

**Verdict.** Verified / Verified but weaker than stated / Not verifiable from what's here / Wrong

**What was recomputed.**

**Dumbest ways this could be wrong, and what rules each out.**

---

## Dead ends

- <what you tried> → <what happened> → <why you stopped>
