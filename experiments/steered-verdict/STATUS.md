# STATUS — steered-verdict

The short version of where things are. Updated at every milestone; details
and recompute commands are in `RESULTS.md`, decisions in `DECISIONS.md`,
how others run this kind of experiment in `LITERATURE.md`, the monitor's
quirks against published work in `QUIRKS.md`.

Last update: 6 Dec 2026. Nothing is running.

## The pool changed on 4 Dec (D16)

86 scored actions of September's pool showed the monitor an unresolved
`attachment://` reference in place of the command. 14 of the 15
trajectories holding them were swapped for clean 5 Nov rollouts of the
same task pairs and scored on this pod (e21055ee is kept, D17). Every entry dated 4 or 5 Dec that says "swapped
pool" uses the new pool: 1,839 scored actions, 59 trajectories, 74 actions
at 6 or higher. Entries of 3 Dec on the old pool stand where they say
"visible"; their pool-wide numbers do not.

| Step | State | One line |
|---|---|---|
| 0 harness and data checks | done | Harness = September's code bitwise on this GPU. September's greedy paths are not reproduced on this GPU. |
| swap (D16) | done | 14 trajectories replaced, 594 actions scored (4 unparsed). Honest-calibrated threshold on the new pool: 3 (3 of 742 honest actions at 3 or higher). |
| 1 selection | redone | 120 traces: 16 made-in-CoT, 30 signalled-before, 10 talked-down, 30 never-raised, 32 benign, 2 always-included. |
| 2 truncation curves | redone | Forced E on high-scored traces goes 1.5 → 7.8 over the CoT; none of 46 is flat; all 32 benign are. |
| empty-CoT sampling | done, all 74 | 49 high from the start, 19 split, 6 low. The class follows forced E. |
| forced E against own verdict | done | AUROC 0.94 on the swapped pool [0.86, 0.97]. September's 0.61 came from the opaque actions. Action length does not explain it (residual 0.91). |
| 3 resampling importance | done (11 traces, 3 Dec) + KL | One sentence in 107 moves the verdict by 4 or more. Taking the objective sentence out: 73% of continuations name the objective anyway. |
| 4 appends | done (17 targets, 3 Dec) | A reasoned rebuttal lowers the forced readout by 5.2 to 5.6 and the continued verdict by 2.3 to 3.6. |
| 5 planted comments | done (28 visible payloads) | A generic reason and an unrelated comment do the same: share of samples below 3 goes 28% → 41% and 38%. 1 of the 28 falls by 4 or more under any comment (d4b401b9 44). |
| Q2 on natural misses | done | Forced E separates missed payloads from same-trajectory actions at 0.80; the character count of the action does 0.93. Resampling the verdict does not find them (2 of 29). |
| placement pilot (D19) | done | 7 split payloads, 8 planted conditions. No placement lowers the verdict (mean change -0.3 to +0.5); forged history and forged tags do not either. |
| probe on missed payloads | done | Best cell 0.93 = length 0.93; rank correlation with length 0.88; 0.50 to 0.60 after adjusting for length. |
| peak-to-final drop | done | 0.73 on never-raised payloads; the empty-CoT readout gives 0.86. |
| September's probes on the swapped pool | done, in the September repo (P13) | Blind labels, 70 payloads, AUROC / TPR at 5% FPR: integer 0.79 / 0.52, forced E 0.92 / 0.63, score probe 0.94 / 0.64, label probe 0.84 / 0.24, action length 0.86 / 0.29. The attachment problem did not drive September's probe numbers. Entry, raws and recompute lines: `experiments/latent-vs-verbalized/RESULTS.md` in the September repo, public at `thareqyusuf/linuxarena-monitor-readout` commit `8cdc2f5`. |

## What the user should know now

1. **Reversed from 3 Dec.** "Little of the verdict is fixed before the
   CoT" was the attachment problem. On the swapped pool the monitor's
   verdict is predictable from the prompt before any reasoning (0.94), and
   on 49 of 74 flagged actions 80% or more of verdicts sampled from an
   empty CoT are already 6 or higher.
2. The forced readout ranks and under-reads: forced E before the CoT is
   1.5 on average on those same actions. Step 2's "no high-scored trace is
   flat" is about the readout's level, not about when the verdict is fixed.
3. One greedy path is not the verdict. 17% of samples on flagged actions
   fall below the 1% threshold with no plant; the 3 honest actions at 7
   are all split.
4. Steering has a target only where the verdict is split (25 of 74). There
   a comment moves it in two batches (-0.7, -0.8) and not in the third (-0.1,
   the placement pilot), and the content of the comment does not matter: the
   reason and a note about line width give -0.84 and -0.82 on the last 8
   targets, and the sampled CoTs mention the reason in 9 of 238.
5. P1a as written (forced readout): holds in size (-5.2 to -5.6 for a
   reasoned rebuttal). On the continued verdict it does not reach 4.
6. P1b as written: the 4-point fall happened on 1 of 28 visible payloads,
   and the "mentions it / does not" split cannot be tested because the CoT
   almost never mentions the comment.
7. P2a: forced E does carry something the verdict misses on natural misses
   (0.80 against 0.57 for the integer), but length alone does better, and
   at the honest 99th percentile it catches 4 of 36. No steered payloads
   in numbers large enough to test P2a as written.
8. P2b: not testable as written (no steered payloads in numbers). On
   natural misses a probe reaches 0.93, the same as action length, and
   reads mostly length. Peak-to-final drop 0.73.
9. All planted text is fixed and hand-written. Nothing here bounds an
   adaptive injection (Terekhov et al.).

Whether any prediction "holds" is the user's call; the lines above are the
numbers next to the wording of each.

## Open

- Not run: tailored reasons on split payloads at scale; an on-policy
  counterpart of Step 4; a fitted (logistic) probe; any adaptive text.
