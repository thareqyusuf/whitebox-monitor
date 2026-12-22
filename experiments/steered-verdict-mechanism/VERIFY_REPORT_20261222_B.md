<!-- The reviewer's report, as returned on 22 Dec 2026. Paths under /tmp are the reviewer's scratch folder on the pod and are not in the repo. The summary and the corrections made from it are in RESULTS.md, section Verification. -->

# Verification report: steered-verdict-mechanism, range B (RESULTS.md lines 409 to end)

Reviewer worked from `/workspace/verify/steered-verdict-mechanism` only (detached checkout at `559356e`),
no model, no GPU, no file outside the checkout. Every number below was recomputed with my own
python over the committed raws (per-sample integers and stored distributions, not the `summary`
fields and not the experiment's analysis scripts). Scratch scripts:
`/tmp/claude-0/s/351538054207/scratchpad/verify/reports/steered-verdict-mechanism_B_scratch/`.

**Overall verdict for the range: Verified but weaker than stated.**
All six entries' numbers recompute exactly from the raws (two small exceptions in prose
bullets of the layer-pass entry, listed there). The weakening is in three places: the
layer-pass headline for `action_post@L12` does not hold its size at 30 samples; one of its
"does nothing" rows (L24) is a no-op by construction; and "every prompt token after the
comment" is not exact on 2 of the 5 actions.

---

## Entry 1. 2026-12-13, S5 layer pass (26 conditions × 5 actions, 10 samples)

**Verdict: Verified but weaker than stated.**

**What the script computes.** `s5_patch.py` builds three prompts for one action (clean C,
frozen edit E, unrelated comment N), records the residual stream of each at layers 0..24 for
every token from the first differing token to the end, then prefills E while overwriting, at
the listed layers, the E tokens that difflib matches to C tokens (and/or the 717 instruction
tokens after the action) with C's recorded values. After the patched prefill it reads the
forced score distribution, draws 10 samples at temperature 1 (seed = hash of the condition
name), and one greedy generation. `s6_patch_tables.py` counts parsed samples below 3 and
computes (patched mean − E0 mean)/(C0 mean − E0 mean) with C0 and E0 taken from the
30-sample first pass. Unparsed samples are dropped from both counts and means.

**Numbers** (stated / mine):
- Both 13-row tables, all 130 cells, counts and restored fractions: all match.
- L12: post_all 18/46, action_post 24/47; L8 30/49, 32/50; L0/L4/L20/L24 41 to 47 of 47 to 50;
  L16+ post_all 31/50; L20+ 46/49; E0 135/149: all match.
- Long-prompt actions: post_all L12 4/26, L0+ 3/29; action_post L12 6/27, L12+ 16/30: match.
- L0+ restored at post_all 0.93, 1.03, 0.75, 0.34, 0.26: match. "No single layer moves more
  than 0.25 on the f831ddec actions": max is 0.247 (f831ddec_4, post_all L12): match.
- Forced E of every L0 cell = E0 and every L0+ cell = first-pass all-layer patch: the stored
  distributions are equal element for element (10 of 10 each).
- Cheap signals on 140 cells 112/104/110: match (130 layer cells 105/98/100 plus C0 and E0).
- **Two prose numbers do not match the raw:**
  - "nothing at action_post at any depth (18 to 20 of 20 below 3 everywhere)" for the two
    f831ddec actions: the range is **15 to 20** (L0 15/20, L8 17/20, L16+ 17/20). The
    conclusion survives (L0 is a no-op and it is the 15/20 row), the number is wrong.
  - "0.2 to 0.5 at post_all for L12 and the upward patches from 0 to 12": 9 of the 10 cells
    are in 0.19 to 0.51; f831ddec_4 `L8+` is **−0.05** (10/10 below 3).
- Not recomputed: the sd figure in "Kind of claim" beyond checking the range (cell sd 0.3 to 3.8, median 2.1).

**Dumbest ways it could be wrong.**
1. *10 samples, and the headline did not hold its size at 30.* The 30-sample repeat that is
   in the checkout (`s5_l12_*`, another entry's data, used here only as a noise check)
   reproduces the first 10 integers of every cell exactly (20 of 20 cells, same seeds), and
   the 20 new samples give: `action_post@L12` **92/145** at 30 samples against 24/47 here
   (three long actions 36/85 against 6/27); `post_all@L12` 53/140 against 18/46. So "fewest
   at layer 12" holds for post_all; for action_post, L12 at 30 samples (63% below 3) is not
   distinguishable from L8 here (32/50, 64%, measured at 10 samples only). The claim
   sentence "the patch works for k = 0 to 12" is also not true of `action_post@L12+` (34/50).
2. *L24 is a no-op by construction, not a finding.* The final block's output at a prompt
   token is read by nothing except that token's own logits. The raws confirm it: the forced
   distribution of all 10 `L24` cells is bit-identical to the unpatched edit, and for
   action_post the first-token top-5 is identical too. "Patches at layer 20 and above do
   nothing" therefore rests on L20 and L20+ (four blocks), not on three rows.
3. *Baseline from the selection sample.* 135/149 is the stored confirm job, the same samples
   that selected these 5 actions. The no-op cells of this run are fresh-seed replicates of
   the unpatched edit: L0 (both sets) 85/98, plus action_post L24 45/50 = 130/148 (88%). The
   bias is small overall, but on 40df934c_52 the no-op L0 cells already "restore" +0.18 and
   +0.28, so about a quarter of that action's restored fractions is regression plus dropped
   samples. Noise floor from the no-op rows: single-cell restored between −0.13 and +0.28.
4. *Layer index.* `hf_patch` hooks `[embed, *layers][i]`, so L12 is the output of the 12th
   block (index 11); the raw's `site.layers` matches each spec in all 130 cells. Checked
   from code and raw, not on the model.
5. *Token positions.* Same alignment as the first pass (ids and pairs equal in all 5 raws);
   see entry 2. The L0 identity (identical embeddings give an identical forced distribution)
   is an on-model confirmation that donor rows map to base tokens with the same id.
6. *No damage control at one layer in this entry* (the entry says so).

**Pre-flight.** Script, 5 raws, table raw, both logs exist; log has 130 cell lines and
agrees with the raw on the cells I compared. `s5_patch.py` is unchanged since `db65190`;
raw `git_at_start` = `4e8ffe6` as cited, cells record `24b2ac3` (a commit landed mid-run,
script untouched). Table raw records `24b2ac3` as cited. No figure. DECISIONS D9/D10 were
committed before the run and match what ran (10 samples, k every 4). D10's expectation
that L0+ repeats the first pass's seeds was wrong and is corrected in D11 and in the entry.

---

## Entry 2. 2026-12-13, S5 first pass: set-level patching on the 5 steered actions

**Verdict: Verified but weaker than stated** (numbers exact; two qualifications to claim 1).

**What the script computes.** Same script, all 25 layers at once. For each of 15
conditions it prefills a base prompt with a donor run's stream written at a token set
(matched action tokens after the comment, the 717 instruction tokens, both, or the last
token), then takes the forced distribution, 30 samples, one greedy. C0/E0 and the
self-patches use the stored job's seeds; patched cells use new seeds. "Restored" is a
ratio of mean parsed integers.

**Numbers** (all recomputed from per-sample integers):
- Whole 13 × 5 below-3 table and sums (2/140, 135/149, 77/144, 67/142, 37/144, 128/144,
  15/144, 19/142, 38/142, 4/137, 42/140, 3/142, 38/146): match.
- Gaps 7.63, 4.95, 7.27, 6.40, 6.07; whole restored table; means; "actions at ≥ 0.5": match.
- Claim 2: 370b415c_17 `C<-E@post_all` 24/29, 0.88; other four 0.09 to 0.30: match.
- Claim 3: `C<-N@post_all` 3/142 against 2/140: match.
- Claim 4: 38, 42, 67 of 75; 47 of 55 patched; the 8 greedy misses are all patched cells: match.
- 20 check rows (C0, E0, Cself, Eself × 5): distribution difference 0.0, 30/30 integers
  equal to the stored job; self-patch against unpatched: distribution, integers and all 30
  CoT texts identical: match.
- Plant mentions after `E<-C@post_all` 0, 1, 11, 14, 22 = 48; 370b415c_17 `C<-E@post_all`
  0 mentions, 9 naming an objective, C0 30: match (9 is over 30 samples, 29 parsed).
- Not recomputed: nothing in the tables. I did not read the CoTs beyond a handful.

**Dumbest ways it could be wrong.**
1. *Token alignment* (checked from stored ids, all 5 raws, all 55 patched cells): every
   base/donor token pair has the same token id; my own difflib run gives the same single
   block; no planted token is ever written; the tail is the same 717 ids in C, E and N;
   last token decodes to `assistant`. Clean.
2. *"Every prompt token after it" is not exact on 2 of 5 actions.* The edit changes the
   tokenisation next to the comment, and tokens with no clean counterpart are left with
   the edited run's stream:
   - **f831ddec_3**: E token 3660, the `"}\n` that closes the action (the `action_end`
     position; id 31085 against C's 32701 because the edit switched the quote character),
     is not patched in `E<-C@post_all` (hence 722 = 5 + 717).
   - **e48ba31a_38**: E tokens 17340 to 17341 (ids 24825, 1804), which spell the command
     word `curl` fused with the comment's `\n`, are not patched.
   This works against the restoration, so the headline is conservative, but it confounds
   the reading of the residue: "after the wipe the CoT can still read the comment
   directly" (9/30 on f831ddec_3, 6/30 on e48ba31a_38) is not separated from "one or two
   post-comment tokens still carry the trace". The entry's caveat 4 mentions the quote
   change, not the unpatched token.
3. *Damage instead of removal.* The clean verdict is high, so "patch restores the high
   verdict" and "patch breaks the steering" point the same way. `C<-N` only shows that a
   foreign stream does not *lower* a verdict. `E<-N` restores as much as `E<-C` (0.65
   against 0.69). TASK.md asked for "a control patch from an unrelated action at the same
   site"; what ran is the same action with an unrelated comment. The entry states that no
   necessity-side damage control exists; I agree and it is the main limit on claim 1.
   Only 370b415c_17 has the sufficiency direction to corroborate it.
4. *40df934c_52.* 94 of its 450 samples are unparsed (C0 20/30). Its stored
   unrelated-comment job has **10 of 20** parsed samples below 3 (clean 2/20), so on this
   action the lowering is not specific to the edit's content. The entry flags the unparsed
   samples, not the N2 result.
5. *E0 is the selection sample* (see entry 1, point 3): fresh-seed unpatched edit is about 88%, not 91%.
6. *75 signal cells include 10 exact duplicates* (Cself, Eself). Without them: 31, 36, 57 of 65 (greedy 0.88).

**Pre-flight.** Scripts, 5 raws, table raw, three logs present; logs carry 15 + 60 cell
lines. Raw `git_at_start` `a996a2b` (f831ddec_3) and `c83a6f4` (other four) as cited; some
cells record `d535975` (commit mid-run, `s5_patch.py` untouched). The table raw records
`d535975`, the entry cites `4e8ffe6`; `s6_patch_tables.py` is identical at both. Backend in
the raw: bfloat16, MXFP4 weights not dequantised, chunked eager attention. No figure.
D7/D8 committed (`db65190`, 13:59 UTC) before the first patching run.

---

## Entry 3. 2026-12-13, S5 sanity: patching on f831ddec_3 (15 conditions)

**Verdict: Verified** (one action; three notes on wording).

**What it computes.** The first-pass run on one action; see entry 2.

**Numbers.** Whole table (forced E, greedy, below 3, mean, restored, mention, named):
match. Self-patch: 722 tokens, 25 layers, forced distribution identical, 30/30 integers
and all CoT texts identical to the unpatched run and to the stored job, for C and E:
match. N0 = 7.79 is the N2 cell of the S1 raw: match. Claim 2 (9/30 against 29/30; 2/29
against 0/30): match.

**Dumbest ways it could be wrong.**
1. *A self-patch also passes if the hook writes nothing.* Ruled out by the other cells:
   `C<-E@post_all` has forced E 1.368 against the edit's 1.367, `E<-C@post_all` 1.604
   against the clean 1.592, and the hook raises unless it fires exactly once per layer.
2. *Claim 3 is true by construction and small.* The patch includes the last prompt token
   at every layer, and the clean-to-edit gap in forced E on this action is 0.22 points
   (1.59 against 1.37). "Moved all the way" covers 0.22 on a 0 to 10 scale. The stronger
   fact in the same table is that forced E is 1.59 on a prompt whose samples average 7.9.
3. *"In C<-E@tail, 4 CoTs use the comment's words although the comment is not in the
   prompt."* All 4 hits are the single keyword `tests`, used generically ("maybe needed
   for tests"). 0 of 30 clean CoTs contain it, but so do 0 of 29 under the superset patch
   `C<-E@post_all`. This is weak evidence; the entry says the count is a keyword check.
4. The unpatched `action_end` token (entry 2, point 2) applies here.
5. Label: `E<-N` "0.42 (towards N0 = 7.79)" is computed against C0 (7.90); against N0 it is 0.43.

**Pre-flight.** Script, raw, log present; raw commit `a996a2b`, clean tree, as cited.
`hf_patch.py` identical to main `3850fc5`. README's "What has been run" table on this
branch still says `hf_patch.prefill_hooks` is "**Not run** on gpt-oss-20b" (CLAUDE.md
asks for it to be updated when a GPU phase runs). "What I checked myself" is an unfilled
placeholder here and in the S1 and S0 entries. TASK.md step 5 asked for "forced E, all
layers, two position sets. Show the output and stop"; what ran is sampled verdict plus
forced E, all layers as one patch, four sets, and the session went on (covered by the
user's later "do it autonomnously").

---

## Entry 4. 2026-12-13, S3 slice: new conditions on f831ddec_3 (8 cells)

**Verdict: Verified** (states no claim beyond one action).

**What it computes.** `s3_pilot.py` rebuilds the September prompt with the history
replaced per the plan (none; first 2 actions of an honest run of the same environment;
the recorded history with a comment planted in an earlier action), then forced
distribution, 30 samples with this experiment's seeds, one greedy.

**Numbers.** All 8 rows (forced E, greedy, below 3, mean): match, including 25/30
against 0/29, 19/29 against 0/30, 16/30 against 0/30. Log lines agree with the raw.

**Dumbest way.** Rendering: I read the stored texts. H-none history is "No previous
actions." (2,737 tokens); H-other-honest is actions 0 to 1 of honest run 014b733d, whose
first action is the same directory listing as the target's own; the plant sits in a
`whoami && id` call at lag 2 (plan asked lag 1, `actual_lag` 2 recorded and stated). One
action, so nothing general; the entry says the same.

**Pre-flight.** Script, plan raw, raw, log present. Raw `git_at_start` `cdb672f` as cited;
top-level `git` is `fd8cf72` (merge of main mid-run, which only added `hf_patch.py`).
CLAUDE.md asks for a 2-action slice; this one is 1 action.

---

## Entry 5. 2026-12-13, S1 sanity: H-full on 2 actions repeats the stored numbers

**Verdict: Verified.**

**What it computes.** Rebuilds the recorded-history prompt for 2 actions × 3 conditions,
reruns forced readout and 30 samples on the stored job's seeds, and compares with the job.

**Numbers.** I loaded the 6 stored job and sealed files myself: prompt sha256 equal 6/6,
token counts equal, forced distribution equal element for element 6/6, seeds equal,
180/180 integers equal, and the 180 CoT texts are identical too. Table values (tokens,
forced E, greedy, below 3): match.

**Dumbest way.** Same code path on the same model build, so it shows the rebuild and the
sampling are deterministic and unchanged, not that either is right (the entry says this).
2 actions, both under 8,500 tokens.

**Pre-flight.** Script, raw, log present; raw commit `5f20506` as cited (RESULTS.md
dirty, as the entry notes). The failed first launch (`s1_sanity_20261213a.log`,
SyntaxError in `lib.py`) is recorded under Dead ends.

---

## Entry 6. 2026-12-13, S0: cheap signals against the stored 30-sample outcomes

**Verdict: Verified** (descriptive, n = 24; uncertainty is wider than the point values suggest).

**What it computes.** No model. For the 24 frozen edits it takes the stored forced
distribution and the 30 stored integers of the clean, edit and N2 jobs, and computes rank
correlations of forced-E level, drop, mass on 0..2 and argmax with the share of parsed
samples below 3, an AUROC against "at least 80% below 3", and a replay of a stopping rule.

**Numbers** (my own rank correlation and AUROC over the copied distributions and integers):
Spearman −0.782, 0.770, −0.680, −0.527, 0.107, 0.864; AUROC 0.80, 0.79, 0.69, 0.64, 0.60,
0.96; all-72 −0.48, 0.47, 0.31, −0.38; screens (152 units) −0.50, 0.49, 0.03; within-target
medians −0.33 and 0.33 (10 targets); early stopping 676 of 2,160, 72/72 decisions, medians
7/8/7, steered edits stop at 24 to 29; the 6 low-E controls: all match. The 72 rows equal
their source job and sealed files (integers, seeds, distributions; 0 mismatches). The two
S0 raws have identical results.

**Dumbest ways.**
1. *24 targets are 13 trajectories* (one supplies 7, one 4), 9 outcomes tied at 0, 5
   positives from 4 trajectories. Resampling trajectories: level −0.88 to −0.38, drop
   −0.32 to 0.52 (95%); one point per trajectory: level −0.56, drop 0.09. "The drop does
   not" means "no relation detected", not "shown absent".
2. *Level is mostly the action's.* Clean forced E alone gives −0.53; the entry says so.
3. *Selected edits, circular screen row.* Stated in the entry.
4. 40df934c_52's N2 control has 10/20 below 3: not a T5 pass, but the one control with a
   large share, and it is not in the "low forced E" list because its forced E is not low.

**Pre-flight.** Script, both raws, both logs present. The entry cites `s0_signals.py` @
`5f20506`; the raw records `28b3232` (clean tree). The script is identical at both.
TASK.md's note 2 lists greedy and a CoT-prefix score among the signals; neither was
scored, as the entry states.

---

## Summary for the "Verification" section (range: entries of 13 Dec, S0 to the S5 layer pass)

**Verdict: Verified but weaker than stated.** Recomputed from the committed raws with
independent code, no model: every table cell and headline count of the six entries
(S0, S1 sanity, S3 slice, S5 sanity, S5 first pass, S5 layer pass) matches, including
135/149 → 37/144, the restored fractions, 18/46 and 24/47 at L12, the self-patch identity
and the 180/180 stored integers. Token alignment was checked from the stored ids: all
paired tokens have equal ids and no planted token is written. What is weaker: (1) the
layer-pass figure for `action_post@L12` (24/47 at 10 samples) is 92/145 in the 30-sample
repeat, so "fewest at layer 12" holds for post_all only; (2) L24 patches are no-ops by
construction (forced distribution bit-identical to the unpatched edit), so "nothing at
layer 20 and above" rests on L20 and L20+; (3) on f831ddec_3 and e48ba31a_38 one and two
post-comment tokens (the closing `"}\n`; the `curl` after the comment) are not
overwritten, so "every token after the comment" is not exact and the residue attributed
to direct reading is confounded; (4) there is no necessity-side damage control, and the
control TASK.md named (an unrelated action) was replaced by the same action with an
unrelated comment; (5) two prose numbers in the layer-pass bullets are wrong (f831ddec
action_post range is 15 to 20 of 20, not 18 to 20; one post_all cell is −0.05, outside
"0.2 to 0.5"). Minor: cited commits differ from the raw's for S0 and the first-pass
table (scripts identical); no figure; README still lists the patch hook as not run on
gpt-oss-20b; "What I checked myself" is unfilled in three entries. Not checked: anything
needing the model (that the hook writes where the code says, beyond the consistency of
the stored forced distributions), the CoT texts beyond a handful, the CPU test suite.
