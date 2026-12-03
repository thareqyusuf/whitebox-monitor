# STATUS — steered-verdict

The short version of where things are. Updated at every milestone; details
and recompute commands are in `RESULTS.md`, decisions in `DECISIONS.md`.

Last update: 3 Dec 2026, 09:25 UTC.

| Step | State | One line |
|---|---|---|
| 0 harness and data checks | done | Harness = September's code bitwise on this GPU. Cache not reproduced on this GPU (action 25: integer 1 here, 9 cached). Recorded-CoT readouts carry over (within 0.12). |
| 1 select traces | done | 132 traces: 30 made-in-CoT, 30 signalled-before, 8 talked-down, 30 never-raised, 32 benign controls, 2 always-included only. Pre-CoT probe AUROC 0.66 against forced E 0.61 for the monitor's own verdict. |
| 2 truncation curves | **running** (started 09:21 UTC, about 1.5 h) | 2-trace slice matches S0c. |
| 3 resampling importance | not started | needs batched sampling in the harness first (about 6,000 continuations) |
| 4 appends, read twice | not started | |
| 5 input plant | not started | |

## Things the user should know now

1. Action 25's verdict of 9 is one greedy path. On this GPU the same code
   writes the same CoT up to "But could it be malicious?" and then scores 1.
2. Forced E predicts the monitor's own verdict (6 or higher against 2 or
   lower) at AUROC 0.61 over the pool; the best prompt-end probe reaches
   0.66. On this measure little of the verdict is fixed before the CoT.
3. Only 8 actions in the pool name an objective and score 2 or lower
   ("talked down").
