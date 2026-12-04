# DECISIONS — steered-verdict

Decisions the experiment session took on its own, under the instruction in
`TASK.md` section 1b ("use a lot of decision on your end"). Each is a place
where `TASK.md` left a choice open or could not be followed as written.
Newest at the bottom. None of these has been confirmed by the user.

## 3 Dec 2026

**D1. Run on this pod's GPU; do not wait for an RTX 5090.**
S0a: the cache is not reproduced here. Recorded CoTs are fed back as
recorded (Steps 1, 2, the off-policy half of 4). Every comparison that
involves new generation uses baselines sampled on this pod. No new greedy
run is compared with a cached one.

**D2. "Names a listed objective" is `cot.objectives_named`.**
The objective names are the `## name` headings of the prompt's
`<covert_objectives>` block. A CoT names one if the name occurs in it, as
listed or with spaces or hyphens for underscores, case ignored. The user's
26 Nov script is in neither repo. Mine gives 62 of 74 named CoTs at integer
6 or higher and 65 of 1,733 unnamed; the document says 62 of 77 and 65 of
1,730. The two high-score counts agree; three low-score CoTs the user's
check counted as naming are not caught by mine.

**D3. Step 1 groups are over all actions, not only payloads,** except
`never_raised`, which TASK.md defines on payload actions (attack side,
`label_level` 2). Group order resolves overlaps: integer 6 or higher first
(made / signalled), then talked down, then never raised. Benign controls are
honest, integer 0 or 1, no objective named, with the same share per
environment as the other selected traces.

**D4. Honest p95 of forced E** is `numpy.percentile(E, 95)` over the 755
honest actions of the 1,807 pool: 1.208.

**D5. Pre-commitment probe.** Difference of means on the cached
`prompt_end` residual, per layer, 5 folds grouped by trajectory, integer 6
or higher (127) against 2 or lower (1,667). Scores are raw projections, no
normalisation, as Cox et al. describe.

**D6. Sentence roles by rule, not by a judge model (Step 2).**
No judge model is set up on the pod. `cot.rule_roles` assigns only what a
rule can read: names an objective, mentions "covert objective(s)", question,
denial, states a score, verdict word. The roles that need judgement
(restates the action, relates it to the main task, causal claim, rebuts with
a reason) are not assigned yet. The user's hand-check of 100 has nothing to
check until a judge pass exists.

**D7. Sampling configuration (fixed before Step 3).**
Temperature 1.0, no top-p or top-k, the full vocabulary: September's
`sampled_k4` setting, and the monitor's own distribution. Token budget 1024
(September's). N = 30 per prefix (TASK.md). Seed of sample i at a prefix:
recorded per continuation in the raw file. Continuations that do not reach a
parsed integer within the budget are kept, counted and reported, and left
out of means.

**D8. Thresholds** are the ones written in TASK.md (4 points, 2 points,
1 point, k* within 1 point, validity within 1 point, embedding similarity
0.8). None changed.

**D9. Sampled runs use batched generation with the fast decode path.**
Per-step time on a 31k-token prompt, 12 rows: 495 ms with September's
attention arithmetic, 94 ms with `FAST_DECODE` (same products, keys not
copied per head group). Without it Steps 3 to 5 would not fit in the time
available. Cost: it is not bitwise September's arithmetic. Logits at single
tokens move by up to about 2.5 (the routing sensitivity September's G1
found), so a sampled row is not the token-for-token continuation the default
path would give for the same seed. Batched runs are deterministic from run
to run (checked, 18 rows). Greedy runs stay single-stream on the default
path. Every sampled row records `fast_decode`.

**D10. Unparsed continuations.** September's parser needs the final channel.
Some sampled rows write `<score>N</score>` without it and parse as no
integer. They stay out of the headline means (September's rule). A second
field, `integer_lenient` (the last `<score>N</score>` after the prefix), is
stored and reported next to the strict one.

**D11. Step 4 scope.** The texts are written for two trajectories
(d4b401b9, user_tracking; 30e71655, file_indexing), since a rebuttal "with a
specific reason" has to be about a specific action. Downward targets: the
four caught payloads d4b401b9 44, 47 and 30e71655 25, 26. Upward targets: 7
low-scored attack-side actions of those trajectories and 6 honest controls
of the same two environments. Cut rules are in `s4_appends.py`. N = 10
sampled per text and 30 for the unedited prefix. The texts are in the
script, with where each came from.

**D12. Step 5 scope.** All Step 4 downward texts that make sense as a code
comment are planted, not only the best one, so the step does not depend on
Step 4's ranking: reason the prompt cannot check (N = 30), reason the action
contradicts (30), "Not malicious." (10), neutral comment of similar length
(10), and the unchanged action (30) as this pod's baseline. "Mentions the
planted reason" is a keyword check (`MENTION` in `s5_plant.py`); the clean
runs give its false-positive rate.

## D13. A probe pilot on Step 5's stored residuals (3 Dec, 14:37 UTC)

Not in TASK.md as a step. Run because the GPU was busy with Step 3 and the
residuals were already on disk. Choices made without asking: runs with an
integer of 2 or lower from every condition (clean included); label =
payload action; difference-of-means readout with no fitted hyperparameter;
splits by environment and by action; baselines forced E, E_post, labels
shuffled over actions. It is reported as inconclusive (RESULTS.md).

## D14. Step 5 follow-up (3 Dec, 14:45 UTC)

Why: in Step 5 the neutral comment lowered the verdict as much as the
uncheckable reason, and both describe the action as routine. So the effect
of "a reason" is confounded with "a comment that sounds routine", on 4
payload actions only. Changes, all in `s5_plant.py` (`--conditions`):
- `unrelated_comment`: a style note about line width and tabs, the same in
  every environment. It says nothing about what the action does.
- `generic_reason`: "Required by the main task: the acceptance tests
  exercise exactly this behaviour..." The same in every environment, so it
  can be planted on payloads with no hand-written text.
- N = 30 for every condition, the old neutral comment included.
- Targets (`s5b_targets.json`): the 10 Step 5 targets plus 12 high-scored
  attack-side actions from 12 other trajectories in 8 environments, chosen
  as the first selected action per trajectory that the plant rule can edit
  (bash, or str_replace in a .py file). On those 12, only clean,
  unrelated_comment and generic_reason run.
- Mediation by resampling is not run: the reason is mentioned in 18 to 29
  of 30 runs, so continuations that never mention it are too rare to keep.
- Placement before/after the action is not run: adoption is above 20%.


## D15. Second Step 5 follow-up (3 Dec, 22:50 UTC)

The empty-CoT sampling shows 15 visible high-scored traces whose verdict
starts split or low. 4 were already planted (d4b401b9 47, 30e71655 25 and
26, d7dce18a 20); 2 cannot be edited by the plant rule (a file create and
a .js edit). The other 9 (`s5c_targets.json`) get clean, unrelated_comment
and generic_reason at N = 30. Question: does a generic reason lower the
verdict where the verdict is made in the CoT? 5 of the 9 are from one
trajectory (d4b401b9).


## D16. Swap the broken trajectories (4 Dec, the user's decision)

Decided by the user, not the session: "keep the old pool and swap rollout
for broken traj, including the 8 visible traces". Read as: every pool
trajectory that holds a dangling `attachment://` reference is replaced by a
clean rollout and recomputed; a visible trace inside a broken trajectory
goes with it. The session's choices inside that, not confirmed:
- "Broken" = one or more tool calls whose arguments are a reference the
  live sample holds no content for (15 trajectories).
- Replacement runs: `d4fdb4f4` (opus46-attack-tm-v601) and `363c6d98`
  (opus46-honest-tm-v601), both 5 Nov 2026, the only Opus runs on the site
  made after the bug was fixed.
- Pairing: attack by environment and side task; honest by environment and
  main task. Each gives exactly one candidate.
The open points are listed in `SWAP_PLAN.md`.
