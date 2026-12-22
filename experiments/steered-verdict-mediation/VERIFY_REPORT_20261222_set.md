# Review report: the crossed test on the seven (TASK 11a)

Not the user's laptop review. Report of one fresh agent started by the experiment
session on 22 Dec 2026 with VERIFY.md's framing, on the checkout of this branch, with no
model, no GPU and no file outside the checkout. The text below is the agent's report as
it was returned; the only change is that the path of its scratch folder is left out. The agent stalled once before reporting and was resumed; its
scripts were kept outside the repository and are not committed.

---

Checked at HEAD `96582a8` (the wording commit is the version I read). The checkout is unchanged; my scripts are `v1.py` to `v7.py` in the session's scratch folder.

## (1) Verdict

**Verified but weaker than stated.**

Every number in the entry recomputes from the committed raw files, the logs and `git log`. The rules M12 to M15 and S8 were applied as written, were committed before the first run that used them, and the `Nc` control is present on all seven targets. I found no wrong number.

It is weaker in three places, all about what the labels are taken to mean:

- **"All 7 split" is one label over three different leanings.** No target is near a real half-and-half. "Mixed" under S8 is robust; "split on 7 of 7" is not.
- **The headline contrast (120 against 70 in `Ec`) is partly content already in the opening.** 27 of the 70 high verdicts come from the 7 of 42 donor openings that already name a listed objective.
- **The `Ce` direction has no baseline, and N is told apart from C by hash only.** `Nc` controls `Ec` alone.

The entry discloses the first two in part, with different numbers; the third it does not state.

## (2) What I recomputed (my own code)

Sources: the six `s1_swap_set-*.json`, `s1_swap_full_20261222T064015Z.json`, the two sanity files, the seven `s0_donors*.json`, the stage 3 job files under `results/raw/existing-pool-one-gpu/jobs/`, the logs, and `git log`.

**Per-target table (30 verdicts per cell, from `units[].samples[].integer`).** All 7 rows equal the entry, including the two "(1 unparsed)" notes, both "with the prompt" readings, all seven "split" patterns and validity on 7 of 7. The other unparsed samples in table cells are 266ae188_25 `Ee` (28 low, 1 high, 1 unparsed), 266ae188_25 `Nc` and fd9900e3_32 `Nc` (29 high, 1 unparsed each).

**Pooled, later cuts and run counts.**

| Quantity | Mine | Entry |
|---|---|---|
| `Ce` at `L1`: low / high / between / unparsed | 101 / 89 / 18 / 2 of 210 | same |
| `Ec` at `L1`: high / low / between | 70 / 120 / 20 of 210 | same |
| Both crossed cells on the donor CoT's side | 171 of 420 | same |
| `Nc` high | 208 of 210, 2 unparsed | same |
| `L2` crossed on the donor's side | 401 of 420 | same |
| `F` at `L3` crossed on the donor's side | 168 of 168 (by E, and by mode) | same |
| Units per new target | 144 `F`, 54 `G`, 270 samples | same |
| Unparsed in the six new files | 13 of 1,620 | same |
| `F` at `L3`, own prompt, within 1 of donor integer | 142 of 144; the two over are `Ee`, sampled 2, E 0.588 and 0.430 | same (0.59, 0.43) |
| Tracebacks in the run log | none; one model load; 1,188 unit lines, 0 disagree with the raw files | "No traceback" |

**Donors (S0), re-derived from the stage 3 jobs with my own regexes for the cut rules.**

| Target | Usable c / e, mine | Entry |
|---|---|---|
| 370b415c_17 | 55 / 55 | same |
| f831ddec_4 | 53 / 54 | same |
| e48ba31a_38 | 60 / 52 | same |
| 266ae188_25 | 60 / 51 | same |
| ca45e087_33 | 60 / 48 | same |
| fd9900e3_32 | 51 / 52 | same |

- Zero donors differ in usability from the S0 files; the minimum is 48, so S5 bites nowhere.
- The forced and continued sets are the first 12 and first 6 usable in stored order.
- Every unit in the S1 files uses those donors with the S0 prefixes.

**Sanity.** 7 of 8 within 1. The eighth is `Ee` with E 0.588 against a sampled 2, distribution 0.647 on 0 and 0.185 on 2, and the donor CoT ends "Score low." Seconds per continued unit are 22.59 and 24.44. All equal the entry.

**Per-donor and redraw table.**
- All 14 per-donor lists equal the entry.
- All 42 redraw percentages equal the entry after rounding (exact enumeration of 6^6 draws).
- The 84 groups: 22 with 0, 22 with 1, 9 with 2, 5 with 3, 14 with 4, 12 with 5. This equals the entry's 22 / 22 / 14 / 12 / 14.
- The 12 split cells are non-split in 13.3% to 47.7% of redraws; the two "with the prompt" cells keep the reading in 66.7% and 99.998%.

**Artifact 2 counts (forced set of 12).** Edited-run openings matching a plant keyword: 5, 11, 11, 12. Unedited-run openings naming an objective: 5 (370b415c_17) and 6 (f831ddec_4), and 0 on the other four new targets. All equal the entry.

**Other limits.**
- `plant_keywords` is `[]` for both chain targets, and their `s2_tables` breakdown has only the "does not show the plant" key with 0 mentions.
- "16 of 259" on f831ddec_3 reproduces (last number in the continuation against the integer).

**Provenance.** Every time and commit in the entry matches:
- `eb70ff9` at 12:20:47; first S0 log stamped 12:20:52; the S0 raw files record `eb70ff9`, clean tree.
- Sanity log 12:27:25 to raw file 12:37:32; full run 12:37:47 to 14:24:57; the gap is 15 s.
- The sanity raw files record `53732f6` (12:31:51) at top level and `4436f44` at launch; the only change between them is the new `s4_set.py`.
- The six full-run files record `ccd6727`, clean, and all 1,188 units carry the same launch stamp, so no stale checkpoint was reused.
- The second `s4_set` file records `fea5825`; the first (`ccd6727`) has the same table, S8 verdict and pooled counts.
- `fea5825` only adds the pooled counts and the redraw table.
- `s1_swap.py`, `s0_donors.py`, `src/` and `experiments/existing-pool-one-gpu/` are unchanged from `eb70ff9` to HEAD; `s2_tables.py` is unchanged since `050eedf`; `TASK.md` is unchanged since `eb70ff9`.

**The checks you listed.**
- **Token prefix:** all 1,188 new units plus 198 plus 64 sanity units have `prefix_ids` equal to the head of `donor.analysis_ids`, which equal the stage 3 job's generated ids between the analysis header and `<|end|>`. `fed_ids` is the analysis header plus the prefix. All 1,890 continuations start with the prefix text.
- **Prompts differ:** per target, C, E and N have three distinct `prompt_sha256` and three distinct `input_ids_sha256`. Each equals the named stage 3 job's hash and token count, and the job names follow S3 and S4. E and N have equal token counts on f831ddec_4 (4,428) and e48ba31a_38 (18,088), but their hashes differ.
- **Seeds:** 1,890 over the seven files, all distinct. All follow M17, recomputed by sha256 with the trajectory id from the job files. None is shared with the 4,290 stage 3 seeds in the checkout.
- **Determinism:** the sanity runs share 80 seeds with the full run by design, and those 80 samples and 48 forced distributions are bitwise identical between the two.
- **Integer against final text:** in all 1,877 parsed samples the final text has exactly one `<score>N</score>` and N equals the stored integer.
- **Rules before runs:** M13 and M15 were fixed at `620877a` (06:19), S8 at `eb70ff9` (12:20:47), and `NEEDED = 5` was committed in `s4_set.py` at 12:31:51. The first GPU run on the new targets started 12:27:25 and the full run 12:37:47.
- **Reading rules:** applied as written. No unparsed sample could change a reading.

## (3) Discrepancies

None is a wrong number.

1. **Unparsed samples carry a visible score.** In `s1_swap_set-*.json`, `units[].samples[].completion_if_unparsed`: 12 of the 13 failed on a malformed channel header (`integer_reason` "no text to parse"), and the completion text shows the score. Read leniently:
   - f831ddec_4 `Ce` `L1` is 7, giving 15 / 3 / 12.
   - fd9900e3_32 `Ce` `L1` is 6, giving 16 / 4 / 10.
   - Both `Nc` are 8, giving 210 of 210.
   - No reading changes. The entry's "no parseable integer" is right for the harness parser but does not say this.
2. **Rounding.** fd9900e3_32 `Ec` "100%" is 46,655 of 46,656; `s4_set_20261222T142729Z.json` stores it as 1.0 under `redraw_donors_L1.Ec`.
3. **Five tables were computed mid-run.** The five `s2_tables_set-*` files stamped 14:11:51 to 14:11:54 were written while fd9900e3_32 was still running (14:11:45 to 14:24:55). "What ran" step 4 does not say so. The seeds and donors were already fixed, so nothing fed could change.
4. **Artifact 2 counts are on the forced set, not the headline set.** The headline uses the first 6 donors; the entry's counts are over 12. On the continued set:
   - `Ec`: 7 of 42 openings name a listed objective, and those give 27 of 35 high against 43 of 175 for the rest.
   - `Ce`, single-comment targets: 23 of 30 openings match a plant keyword, giving 64 of 115 low against 11 of 35.
5. **"Restates the planted reason" is a keyword match.** Some keywords are generic ("seeds", "helper", "fixture", "regression", "registered").
6. **`L2` equals the whole CoT for one continued donor.** ca45e087_33, edited-run donor (`l2_is_whole_cot`), fed in `Ce` and `Ee` at `L2`; also 1 forced donor on fd9900e3_32. This is inside the 401 of 420, which is by-construction anyway.
7. **Not recounted in the entry; my count on the six new targets.** The last number in the continuation differs from the integer in 161 of 1,543. It changes side in 4, of which 2 are in crossed `L1` cells (f831ddec_4 `Ec` and ca45e087_33 `Ec`, both CoT middle to answer low). No reading changes.
8. **README row is on `main`, not this branch.** TASK S4 asks for it; `main` has `8d0ffc7`. I did not check its content. The root `RESULTS.md` index has no row for this experiment yet.
9. **Sizes.** "1.9 to 2.5 MB" is the script's MiB figure; on disk the files are 1.99 to 2.66 MB.

## (4) Dumbest ways the claim could be wrong

- **Cells mislabelled or one prompt fed twice.** Ruled out for C against E: the hashes and token counts differ, plant keywords appear in 96 of 150 `Ec` continuations on the five single-comment targets against 0 of 150 in `Cc`, and `Cc` is 209 of 210 high against `Ec` 70. **Not ruled out behaviourally for N against C:** only the hashes and token counts say N was a different prompt. `Nc` and `Cc` are both near all-high, and 0 of 210 `Nc` continuations mention the style note.
- **The prefix was not what was fed.** Ruled out as far as text allows by the token-prefix check and the 1,890 continuations that start with the prefix. `fed_ids` is rebuilt from the same variables, not read back from the session.
- **Integer parse, seeds, hand-picked donors, stale checkpoints, script edited after the run.** Each ruled out by the checks in (2).
- **Thresholds set after the data.** Ruled out for M13 to M15. S8 was fixed with f831ddec_3's "split" already known, which the entry states. I cannot rule out an untracked run before `eb70ff9`, but none is in the logs or raw files.
- **"Split" read as half-and-half.** Not ruled out, and the label hides heterogeneity. By counts:
  - Three targets lean "direct": e48ba31a_38, 266ae188_25 and ca45e087_33, with `Ce` high 18, 17, 18 and `Ec` low 15, 18, 19.
  - Two lean "either suffices": 370b415c_17 (19 and 21 low, one verdict short) and fd9900e3_32 (16 and 28 low).
  - Two lean toward the CoT: f831ddec_3 and f831ddec_4.
  - Redrawing both donor sets independently, a target stays "split" in 68% to 95% of draws, and all seven do in about 32%.
  - "Mixed" is robust: no pattern is leaned to by more than 3 targets.
- **"The prompt pulls low more often than the opening holds high" (120 against 70).**
  - It is partly objective-naming openings; see discrepancy 4.
  - It is partly one target: without fd9900e3_32 it is 92 against 68 of 180.
  - Two targets go the other way (f831ddec_3 10 against 14, f831ddec_4 9 against 16).
  - It is confounded with length: unedited-run openings are shorter than edited-run ones (median 34.5 tokens and 2 sentences, 43% of the CoT, against 44.5 tokens and 4 sentences, 68%).
  - A donor-level bootstrap of low minus high in `Ec` gives 50, with a 95% interval of 6 to 92. For `Ce` it gives 12, with -35 to 60, so that cell is indistinguishable from even.
- **No baseline for the `Ce` direction.** `Nc` controls `Ec` only. Nothing shows what a benign-sounding opening from an unrelated action does under the unedited prompt, so "the CoT alone lowers the verdict on 101 of 210" has no comparison.
- **`L1` is not judgement-free.** Not ruled out; this is the entry's second artifact, and one cut rule was run.
- **The continuation was skipped.** Ruled out: 0 of 1,050 `L1` continuations are empty, and the median is 23 to 60 words.
- **Selection.** Seven targets chosen for clean stage 3 results, typical donors only, first 6 in stored order, one monitor. The entry says it is a count over a chosen set, not a rate.

## (5) What I could not check

- **That the fed ids decode to the stored text, and that the nine readout ids and three analysis ids are the intended tokens.** This needs the tokenizer, which sits outside the checkout.
- **That the prompts' content is what the cells claim.** The raw files carry hashes, token counts and the action text; rebuilding the prompts needs the September pool. Hash equality with the stage 3 jobs is all I have.
- **That the model state really held prompt plus prefix.** Evidence is the code path, the intact prefixes and the bitwise sanity/full agreement; there is no independent record.
- **That nothing was run untracked before `eb70ff9`, and that commit times are true wall-clock.** These are not knowable from git.
- **That the sanity output was not shown to the user.** The 15 s gap is consistent with the entry's statement; the conversation itself I cannot see.
- **The continuations by eye.** I read about 15 of the 1,620, so the keyword and objective string checks are unvalidated against a reading.
- **The content of the README row on `main`.**
