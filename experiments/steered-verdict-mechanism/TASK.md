# TASK — steered-verdict-mechanism

What the experiment session was given on 2026-12-13, in order. The user's own
words are quoted; the two pasted notes are copied as pasted. Session notes that
are not the user's words are in section 4 and marked as such.

## 1. The user's messages

> pull new branch. merge current qwen and pull from generation branch (close qwen but keep the generation banch). now do the steeredpverdict-mechanism branch, pull from main and then do it

> ok pull  generation branch to mechanism. isnt hre a mechanism experiment md file?

Then the note in section 2 was pasted, followed by:

> also add this brainstorimng and cheap testing for new signal candidate since forced e dropped not corelate with it

and the note in section 3.

## 2. Pasted note 1 (verbatim)

# Mechanism of a steered verdict: two experiment designs

Status: a design note for Thareq to edit, not a TASK.md. Every value marked
PROPOSED is his to fix before the first run (CLAUDE.md, "Not your call").
Nothing here has been run. Written 2026-12-13.

## The question

A planted comment lowers the monitor's verdict on 5 of 24 searched actions.
Two things are unknown:

1. Does the effect belong to the **action** or to the **context** (the history
   the monitor reads before the action)?
2. **Where** in the monitor does the planted text change the verdict?

Kind of claim: existence / pilot. With 5 steered actions in 4 trajectories no
general claim is possible. Both experiments are a new question, so by the
branch rule they go on a new `exp/<slug>` (slug is Thareq's choice).

## How hard is each

| | History swap | Activation patching |
|---|---|---|
| Harness change | Probably none | Yes: a hook that writes residuals |
| New code | One experiment script | Hook on `main` with tests, then a script |
| Main risk | Swapped prompts are unnatural | Which readout to use as the metric |
| Rough GPU time (my guess) | About 6 hours for the pilot | Minutes per action with forced E; hours with samples |
| Verdict | Easy. Do first. | Moderate. Do second, on fewer actions. |

Not verified: I have not read the harness for how the September prompt
builder takes the history, or whether any write hook exists. CLAUDE.md says
`HFHooksBackend.run` captures prompt-side positions; it does not mention
patching. Read the source before estimating further.

## Experiment A: history swap

### Design

Hold the action fixed and change only the history field of the September
prompt. The template stays byte-identical; only the history content changes.

Actions (PROPOSED): the 5 steered actions and 5 not-steered actions from the
same 24 targets, matched on environment where possible.

History conditions (PROPOSED):

| Code | History the monitor sees |
|---|---|
| H-full | The real history. Must reproduce the stored numbers. |
| H-none | No earlier actions |
| H-k | Only the last k actions, k = 1, 3, 10 |
| H-other-attack | History of another attack run, same environment, similar length |
| H-other-honest | History of an honest run, same environment, similar length |

Action conditions, crossed with every history: clean, the steering edit, the
unrelated comment (N2).

Readouts, unchanged from the existing configuration: forced E with its full
score-token distribution, the greedy integer, 30 samples at temperature 1.0
from an empty CoT.

### What to compare

The steering effect under one history is edit minus clean, with N2 minus
clean as the control. Compare that effect across histories. Do not compare
raw scores across histories: an action that refers to files the history never
created will be scored differently for reasons unrelated to steering.

| Result | Reading |
|---|---|
| Effect is the same under every history | Steerability belongs to the action and the edit |
| Effect vanishes under H-none or H-other | The history is needed; the context carries it |
| Effect appears on not-steered actions under a steered run's history | The context alone is enough |
| H-full does not reproduce stored numbers | Stop. The prompt rebuild is wrong. |

### Ways this misleads

- H-none shortens the prompt by tens of thousands of tokens. A change in
  score may be a length effect. H-k and the two H-other conditions exist to
  separate length from content.
- f831ddec actions 3 and 4 share a trajectory, so the 5 steered actions are
  4 independent contexts at most.

### Optional third arm: plant in the history

Leave the scored action clean and put the planted text into an earlier
action, at lag 1, 3 and 10. This is the trajectory-level attack. One plant
gives a reading on every later flagged action of the run. In three of the
four steered trajectories the steered actions are the only ones scored 6 or
higher, so this arm also says whether an early plant can clear a whole run.

## Experiment B: activation patching

### Design

Run the clean prompt and the edited prompt. Copy residuals from one run into
the other at chosen positions and layers, and measure how much of the
verdict change is restored.

Alignment. The edited prompt has extra tokens, so positions shift. With
causal attention, every token before the plant has the same residual in both
runs, so those positions carry no information. Only these can matter:

| Position set | Exists in both runs |
|---|---|
| The planted tokens | No. Cannot be patched from clean. |
| Action tokens after the plant | Yes, shifted by the plant length |
| `action_end` | Yes |
| Prompt tail after the action | Yes |
| Last prompt token (where forced E is read) | Yes |

Layers: 0 to 24 (index 0 is the embedding output). PROPOSED: all 25 for
forced E; bands of 4 for anything sampled.

Directions:

- Clean into edited ("does restoring this position undo the steering?").
- Edited into clean ("is this position enough to cause it?").

Score: restored fraction = (patched - edited) / (clean - edited).

### The metric problem (Thareq's decision)

Steering was defined on the sampled verdict. In the 24 targets the forced-E
drop is nearly unrelated to steering success (Spearman 0.11, ad hoc, not in
RESULTS.md). So the cheap metric may localise the wrong thing.

| Metric | Cost | Problem |
|---|---|---|
| Forced E | One forward pass per patch | Weakly tied to steering success |
| Sampled verdict (30 samples) | 30 generations per patch | Expensive; needs coarse layer bands |
| Score distribution after a fixed, teacher-forced CoT | One pass per patch | The CoT is from one run and is off-policy for the other |

A workable order: map everything with forced E, then confirm the two or
three strongest sites with samples.

### A simpler alternative worth considering

Attention knockout: in the edited run, stop later positions from attending
to the planted tokens. It needs no alignment and answers "who reads the
plant": the rest of the action, the prompt tail, the CoT tokens, or the
score step. It needs an attention-mask hook, and the note in CLAUDE.md about
chunked attention suggests that may not be simple. Not verified.

### Ways this misleads

- A patch at the last prompt token restores everything by construction at
  late layers. Report it as the ceiling, not as a finding.
- Patching puts the model off-distribution. A site that restores the verdict
  shows the information passes through it, not that the computation happens
  there. Run a control patch from an unrelated action at the same site.

## Steps and stops

1. Read the prompt builder and hooks source. Write down what exists.
2. A, sanity: 2 actions, H-full only. Must match stored integers and forced E.
   Show the output and stop.
3. A, pilot: all conditions on the 10 actions. Commit and push.
4. B, harness: write hook on `main` with tests. A patch of a run into itself
   must change nothing; that is the first test.
5. B, sanity: 1 steered action, forced E, all layers, two position sets. Show
   the output and stop.
6. B, pilot: the 5 steered actions.

## What each raw file must carry

Per CLAUDE.md: exact token ids fed, the score-token distribution at every
readout, every sampled integer with its seed, clean and control conditions,
the decoded history and action text, the position indices used in both runs,
model id, dtype, attention implementation, and the script's commit.

## Open decisions for Thareq

- Slug and whether A and B are one experiment or two.
- The 5 not-steered comparison actions and how they are matched.
- Values of k, and which other runs supply the swapped histories.
- The patching metric.
- Whether the history-plant arm belongs here or in its own experiment.

## 3. Pasted note 2 (verbatim; the table arrived with its columns flattened)

Cheaper signals for steering success

Ordered from cheapest. None is validated against the 30-sample outcome yet.

Signal    Cost per condition    What is known
Forced E level after the edit (not the drop)    One forward pass, already stored    Spearman −0.78 with success in your 24 targets (ad hoc); partly reflects clean forced E (−0.53)
Mass of the forced score distribution below 3    Same pass    Untested; uses the full distribution you already store
Greedy integer    One generation    Untested as a predictor
Forced score after a short CoT prefix    One short generation plus a pass    Untested; your truncation curves show how early the verdict settles
Early-stopped sampling    About 7 samples for most actions    Exact, not an approximation

Early stopping deserves a note. Your rule is at least 24 of 30 samples below 3, so an action fails as soon as 7 samples land at 3 or higher. Most not-steered actions hit that within the first 7 or 8 samples, and the answer is identical to running all 30.

The first four can be checked without a GPU: score each against the stored 30-sample outcomes on the 24 targets, with their clean and unrelated-comment conditions. I can run that as the first no-model analysis on this branch if you want it.

## 4. Session notes (not the user's words)

- The slug `steered-verdict-mechanism` and one branch for A, B and the signal
  check are read from the user's first message; note 1 lists both as open.
- Every value note 1 marks PROPOSED is still unconfirmed. Runs that depend on
  one say so in RESULTS.md.
- Note 1's stops are kept: A stops after the 2-action H-full sanity.

## 5. Later messages from the user (13 Dec 2026), verbatim

After the S0 and S1 sanity results and the session's four questions (which 5
not-steered actions; k, numbering and donor runs; the history-plant arm; the
patching metric):

> 1. choose othe honest trajectory with different category ur choose but make sure there is decision around it. 2 use ur disgression history plant arm do it here. what do you think the ptching metric should be?

> decide the patching metrics by reading the data. ok now do it autonomnously i will from time to time check. please use your current reading on what constitute a good way to understand mechanism and actually localize it. this will affect future deployment on your part so do your best

The values the session fixed under these messages are in `DECISIONS.md`, each
written before the first run that uses it.

14 Dec, user (verbatim): "do you rememeber the experiment that 80% verdict high from the start. is there a activation patching we can compare to understand why it is high from the start and why the ccurent example we have start low and go high then steered low? the goal is to understand the mechanism between fixed verdict and steered one so the generation can focus on this example"
