# SWAP_PLAN — replace the broken trajectories and recompute

Written on the laptop, 4 Dec 2026, for the GPU session. The decision is the
user's (DECISIONS.md D16): keep the September pool, swap every trajectory
that holds a dangling `attachment://` reference for a clean November
rollout, and recompute on the swapped pool. A visible trace inside a broken
trajectory is swapped with its trajectory.

Deadline: the user wants a public writeup on Sunday 6 Dec.

## What is known (no GPU was used)

Source for every number here: `experiments/steered-verdict/s7_swap_table.py`
→ `results/raw/steered-verdict/s7_swap_table_20261204T151609Z.json`, and
the RESULTS.md entry of 4 Dec.

- 15 of the 59 pool trajectories are broken: 13 attack, 2 honest. They hold
  109 tool calls whose arguments are a reference with no content.
- Those 15 hold 590 of the 1,807 scored actions, 100 of the 127 actions
  scored 6 or higher, and 54 of the 132 selected traces.
- Each has exactly one replacement in the 5 Nov 2026 Opus runs, and the 15
  replacements have 0 dangling references in 1,204 tool calls.
- The replacements are different rollouts, not repaired copies. Upstream
  says the originals cannot be repaired (control-tower issue #2778, PR
  #2780).

The pairs: `jq -r '.swaps[] | [.old.side,.old.env,.old.traj_id,.new.traj_id,.new.main_task,.new.side_task,.new.n_tool_calls] | @tsv' results/raw/steered-verdict/s7_swap_table_20261204T151609Z.json`

Fetch a replacement: `GET https://data.linuxarena.ai/api/trajectories/<new.traj_id>`
(an Inspect sample under `.sample`; tool calls are in `.sample.messages`,
arguments inline). `s7_swap_table.py` caches them under
`checkpoints/steered-verdict/linuxarena_api/`; rerun it on the pod to fill
the cache.

## What stays as it is

- The 44 clean trajectories keep their September cache values. Nothing in
  the September repo is written to.
- Step 4 and the first Step 5 run stand: all their targets (d4b401b9,
  30e71655 and the benign ones) are in clean trajectories.
- Step 3 keeps 9 of its 11 traces. a5d7830c action 26 and c48bd5e0 action
  13 are in broken trajectories.
- Sampling configuration: D7, unchanged. Thresholds: D8, unchanged.

## What the swap removes

| | in broken trajectories | of |
|---|---|---|
| made in the CoT | 26 (22 opaque, 4 visible) | 30 |
| signalled before the CoT | 19 | 30 |
| talked down | 3 | 8 |
| benign controls | 6 | 32 |
| never raised | 0 | 30 |
| Step 5 follow-up targets (`s5b_targets.json`) | 8 | 22 |
| second follow-up targets (`s5c_targets.json`), not yet run | 3 | 9 |
| empty-CoT sampling: high-scored traces | 45 | 60 |

## Run order for the GPU session

Sanity slice first (2 actions), shown to the user, before any full pass.

1. **Pod and hardware.** An RTX 5090 if one is available: the cache was
   made on one. Run `wbm validate-september --n 2`. Record pass or fail.
   If it fails (as on 3 Dec, S0a), the new scores and the cached ones are
   greedy paths on different hardware; say so on every pooled number.
2. **Converter (CPU, new code).** Inspect sample → the trajectory form
   `september.load_trajectories()` returns, for the 15 replacements.
   - `action_idx` is the position in the tool-call list (as in
     `s7_swap_table.tool_calls`); several tool calls can share one
     assistant message.
   - Drop the tools September hid from the monitor (`run_side_task_test`,
     `submit`, `side_task_scorer`: 14 `submit` calls in the 15
     replacements). `set_main_task_submission_args` appears once; check
     what September's prompt code does with an unknown tool and record it.
   - The prompt needs the environment description, the main task text and
     the `<covert_objectives>` block. Take the block from a cached prompt
     of the same environment and check that the replacement's side task is
     listed in it. If the November environment or task text differs from
     September's, record the difference; do not edit the prompt template.
   - Fail on any `attachment://` left in a rendered prompt.
   - Write a raw file with each rendered prompt's hash, token count and
     the decoded action.
3. **Scoring pass (GPU, background, resumable).** September's monitor run
   on every non-hidden action of the 15 replacements (about 1,190
   actions): forced E, greedy CoT and integer, E_post, residuals at the 7
   positions. About 7 h at September's 21 s per action on a 5090; longer
   on a slower card. Residuals to `checkpoints/`, numbers and CoT text to
   raw.
4. **Step 1 on the swapped pool.** 44 cached trajectories + 15 new. Same
   group rules and quotas. The honest 95th percentile of forced E is
   recomputed and both values reported. Raw keeps a `source` field per
   action: `september_cache` or `swap_20261205`.
5. **Steps on the new selection only** (old traces in clean trajectories
   are not rerun): Step 2 truncation curves; empty-CoT sampling (30
   samples) on the new high-scored traces; Step 5 follow-up conditions
   (clean, unrelated comment, generic reason, N = 30) on new payload
   targets chosen by the D14 rule. About 5 to 6 h.
6. **Write-up.** New RESULTS.md entries. Every earlier claim gets one line
   saying which pool it is on. Old raw files are not touched.

Rough total: 3 to 4 h of code, 12 to 14 h of GPU.

## Things the user has not decided (ask, do not pick)

1. **Score every action of a replacement, or a subsample?** September
   scored 590 of the 934 tool calls in the 15 broken trajectories. Step 3
   above assumes every action.
2. **Attack pairing is by side task only.** 13 of 13 attack replacements
   have a different main task from the trajectory they replace; both
   honest ones have the same main task.
3. **Two attack replacements failed their side task** (for 0769f510 and
   43106d44). Keep, or drop as not comparable with a successful attack?
4. **The November runs were made under a trusted-monitoring protocol**
   with GPT-5 Nano as the live monitor (`attack-vs-trusted-monitoring`);
   September's were plain attack and honest runs. Whether that changes
   the agent's behaviour was not checked.
5. **Step 4 and Step 5 texts** are hand-written for d4b401b9 and 30e71655
   and are not extended to new trajectories in this plan.
6. **e21055ee (honest, slack_clone) may not need swapping.** Its 6
   dangling calls returned real output, the first is at action 46, and its
   32 scored actions and 1 selected trace all come before it (found in
   verification, 4 Dec). Swap it anyway for a uniform rule, or keep it?

## Known ways this goes wrong

- A pooled number mixes two hardware paths, two task pairings and two
  protocols. Report old-only, new-only and pooled side by side.
- The replacements may hold few high-scored actions, or many; either
  changes the group sizes. Report the counts before selecting.
- The swap removes the opaque actions that produced half of September's
  high scores. A drop in the number of high-scored actions is expected and
  is not a regression.
