# steered-verdict-trusted-monitor

Two things live here, and they stay apart:

- **The harness**, `src/whitebox_monitor/`: runs a trusted monitor on one
  agent action and returns the integer score, the expected score E, and
  residuals. It holds no experiment logic.
- **The experiments**, `experiments/<slug>/`: the steered-verdict work
  (truncation curves, resampling, appends, input plants, probes, analysis).
  Experiments import the harness. The harness never imports an experiment.

Read this before doing anything.

## The one thing

I am being evaluated on whether I catch your mistakes, not on whether you
produce results. A plausible-looking wrong result is worse than no result,
because it costs me hours to discover and it sinks the writeup if it survives.
Optimise for me being able to check you fast.

## Environment (GPU pod)

- Repo: `/workspace/whitebox-monitor`. Everything persistent is under `/workspace`.
- Python: `/workspace/venv-wbm` (made by `scripts/pod_setup.sh`; torch 2.14.0
  cu130, transformers 5.17.0, the versions September ran). `uv pip install`
  to add packages, and pin them in `pyproject.toml`.
- Weights cache: `HF_HOME=/workspace/hf`. Never download to the container disk.
- Every GPU run: `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`.
- Check the GPU before trusting it: `nvidia-smi` listing the card is not
  enough. `python -c "import torch; torch.zeros(1, device='cuda')"` must work.
- On a dev machine with no GPU: `.venv/`, see the README.

## Commands

```sh
/workspace/venv-wbm/bin/python -m pytest     # CPU suite; gpu / needs_cache tests are deselected
/workspace/venv-wbm/bin/ruff check .
/workspace/venv-wbm/bin/wbm run --help
```

On a pod whose CPU quota is far below its core count (`nproc` 64,
`/sys/fs/cgroup/cpu.max` about 7 CPUs), torch starts 64 threads and the CPU
suite takes over ten minutes instead of about one. Prefix it with
`OMP_NUM_THREADS=6`.

Run the CPU suite and ruff before every commit that touches `src/` or
`tests/`. Small commits, one concern each.

## The September cache: referenced, not copied

The September experiment is not migrated into this repo. Its cache and raw
files stay where they are and are read by path. Nothing here writes to them.

| What | Where |
|---|---|
| September working repo (all branches, raw files, scripts) | `/workspace/judge-llm-l-probe-experiment-on-linux-arena` |
| Activation shards, `scores.jsonl`, trajectory export | `<that repo>/checkpoints/local-monitor-activations/` |
| Consolidated `acts.npy` `[2012, 7, 25, 2880]` float16 + index | `<that repo>/checkpoints/latent-vs-verbalized/` |
| Score records (committed, with CoT text and generated ids) | `<that repo>/results/raw/local-monitor-activations/g4_main*_scores_*.jsonl` |
| Action labels, pinned at `297ef42` | `<that repo>/checkpoints/latent-vs-verbalized/action_labels@297ef42.json` |
| Public snapshot the harness is pinned to (`788c25f`) | `/workspace/linuxarena-monitor-readout` |

- `experiments/<slug>/september.py` is the one loader. It takes the root
  from `SEPTEMBER_REPO` (default: the path above) and fails with a clear
  message if a file is missing. Do not hardcode September paths elsewhere.
- The `checkpoints/` there are gitignored and exist **only on the
  `/workspace` volume**. If the volume goes, 4.8 GB of activations go.
- A raw file written here must still let the laptop recompute its headline
  number without the cache: copy the cached values a number depends on
  (integer, E, CoT text, token ids) into the raw file. A pointer into the
  September cache is provenance, not evidence.

## Harness rules that are easy to break

- **No experiment logic or analysis in `src/whitebox_monitor/`.** No probe
  training, statistics, plots, AUROC, sentence roles or claims about
  results. Those go in `experiments/<slug>/`.
- **`core/` imports no framework**: no torch, transformers, Inspect,
  ControlArena or vLLM. Tokenizers are duck-typed.
- **Do not change E, the integer parsing, or the September prompt.**
  `core/readouts.py` and `core/september.py` (vendored block and
  `core/data/old_action.md`) must match
  `thareqyusuf/linuxarena-monitor-readout` at `788c25f`. Golden hashes in
  `tests/september_fixture.py` come from the original module; regenerate
  them only from it. If validation against the September cache fails,
  report the differences and stop.
- **No silent fallbacks.** A missing logprob, an unparseable score or an
  unresolved position raises, or returns `None` with a reason in `meta`.
  Never substitute a default number.
- **Every number carries its provenance**: model id, backend, package
  versions and the token index used go in `meta`.
- **Do not claim anything is validated on gpt-oss-20b unless it was run.**
  The README's "What has been run" table is the record; update it when a
  GPU phase is run, and mark unrun checks "Not run".
- **Do not write against framework APIs from memory.** ControlArena, Inspect
  and vLLM-Lens change often. Read the installed source for every
  signature, and keep the exact pins in `pyproject.toml` and the README in
  step.

## Running experiments

- **One model load per run.** A script that needs the model loads it once
  and does all its work in that process. Use `backends.hf_session.HFSession`
  so one prompt is prefilled once (a 30,000-token prefill is about 17 s) and
  every readout, append and sampled continuation reuses it.
- Before a long run, sanity check on a tiny slice (2 actions) and show me
  the output. Do not launch the full sweep until that looks right.
- Anything that runs longer than ~10 minutes is a background script with a
  logfile in `logs/<slug>/`. Checkpoint expensive artifacts (residuals,
  sampled continuations) to `checkpoints/<slug>/` as you go, and make the
  script resumable, so a dead pod costs minutes and not the night.
- Every plot gets `plt.savefig("results/figures/<slug>/<name>.png", dpi=150)`.
- Fix the sampling configuration (temperature, seeds, N, token budget) and
  every threshold in `TASK.md` before the first run that uses them.

## The filesystem contract

Everything is namespaced by experiment slug, so experiment branches never
touch the same files and merge cleanly.

```
experiments/<slug>/TASK.md       the prompt this experiment was given, verbatim   (committed)
experiments/<slug>/RESULTS.md    this experiment's claims, each one traceable     (committed)
experiments/<slug>/*.py          its scripts                                      (committed)
results/raw/<slug>/              every raw output, append-only, NEVER overwritten (committed)
results/figures/<slug>/          plots as PNG                                     (committed)
logs/<slug>/                     stdout from runs                                 (committed)
checkpoints/<slug>/              expensive intermediates                          (gitignored)
RESULTS.md                       index: one row per experiment, edited on main    (committed)
```

Raw outputs are append-only. If a run supersedes an earlier one, write a new
file with a new timestamp. Don't overwrite. I need to be able to compare.

Raw outputs are also **small**: JSON/CSV of the numbers, never tensors. Keep a
single raw file under ~10 MB. Anything bigger is a checkpoint, not a raw
output; write a raw file next to it that holds the numbers derived from it.

Scripts find their namespace from their own location:
`SLUG = Path(__file__).resolve().parent.name`. Never hardcode a slug.

## Branches: one experiment, one branch

- `main` holds the harness, infra, docs, templates, and the `RESULTS.md`
  index. No raw results are ever committed directly to main.
- Each experiment lives on `exp/<slug>` (lowercase, hyphens; name the
  question, not the method). Start one with
  `bash infra/new-experiment.sh <slug>` from a clean main.
- Commit messages on the branch are `exp(<slug>): <what ran>`.
  `infra/handoff.sh` writes them for you.
- A follow-up that changes the *question* is a new experiment and a new
  branch. A follow-up that changes seed, size, or a bug fix stays on the
  branch as another run.
- **Harness changes discovered mid-experiment go on main** (or a short
  `infra/<thing>` branch), with tests, then `git merge main` into the
  experiment branch. Never smuggle them into an `exp(...)` commit;
  handoff.sh will warn. A raw file records the commit it ran at, so the
  harness version behind every number is known.
- Branches are merged into main with `git merge --no-ff exp/<slug>` **after
  the laptop-side review has written its verdict** into the experiment's
  `RESULTS.md`. Dead experiments get merged too. The merge commit updates
  the row in the root `RESULTS.md` index.
- Branches are never deleted after merge, and never force-pushed.
- Commits are mine alone: no `Co-Authored-By` trailers.

## Handoff: pod → GitHub → laptop

The pod is rented and gets terminated. The laptop has no GPU. The review
(`VERIFY.md`) happens on the laptop, from the git checkout alone, without
the model and without the September cache. That drives three rules:

1. **Every run ends with a commit and a push.** Script, raw JSON, figure,
   log, and the entry in `experiments/<slug>/RESULTS.md` go in together.
   Run `bash infra/handoff.sh "<what ran>"`. It refuses if you are on main,
   if no raw file changed, if RESULTS.md was not touched, or if a staged
   file is over 10 MB.
2. **The raw file must let someone recompute the headline number without
   the model.** It carries the *inputs* to the number: the exact token ids
   fed, the score-token distribution at every readout (not just E), every
   sampled continuation's integer with its seed, main *and* control
   conditions, model id, dtype, attention implementation, template date,
   and the git commit of the script.
3. **Decoded text goes in the raw file too.** CoT sentences, appended text,
   planted comments, the decoded token at every position: whatever a
   reviewer would want to eyeball goes in as strings.

## The citation rule

**Every quantitative claim in `RESULTS.md` must carry:**

1. the script that produced it,
2. the path to the raw output file it came from,
3. a one-line command that recomputes the headline number from that raw file.

If a claim can't carry those three things, it isn't a result yet, it's a
hunch. Mark it as one.

## Experimental standards

**Know which kind of claim you're making.** An existence proof permits
cherry-picking a striking example. A general claim does not, and needs
baselines. State which one you're going for before running anything.

**Baselines are not optional for general claims.** If you didn't run a
baseline, the number is uninterpretable and should be labelled as such.

**Report failures.** Experiments that didn't work, runs that OOM'd,
hypotheses that died: these go in `RESULTS.md` too.

## How to report to me

- Say what you actually ran and what actually came out. No "successfully
  implemented". Describe the behaviour and let me judge.
- When a result looks good, say so **and** name the two most likely ways it's
  an artifact.
- Flag uncertainty explicitly. "I think this is right but I didn't verify X"
  is useful. Confident phrasing over unverified work is not.
- If you had to guess at an API, a hyperparameter, or what I meant, say where.

## Not your call

These are mine. Ask, don't decide:

- **What hypothesis we're testing** and whether the evidence supports it.
- **Experimental design**: which controls, which baselines, which
  comparison, which traces, which sampling configuration, which thresholds.
- **Changing the metric mid-project.** If the current metric looks bad, tell
  me it looks bad. Do not switch to one that looks better.
- **Declaring an experiment worked.** Report the numbers. I decide.

## Never

- Write to, delete or overwrite anything in the September repo or its cache.
- Delete or overwrite anything in `results/raw/`.
- Commit results to `main`, or leave a finished run uncommitted or unpushed.
- Force-push or delete an `exp/*` branch.
- Put secrets in the repo (they live in `/workspace/.env`).
- Write claims into `RESULTS.md` that your own outputs don't support.

## Things worth knowing about the harness

- Layer index 0 is the embedding output; `i` is the output of block
  `i - 1`. vLLM-Lens counts from the first block, so its backend shifts by
  one and cannot return layer 0.
- Two position rules exist on purpose. `action_last` is the last token
  entirely inside the action. `action_end` is the token containing the
  action's last character (September); in the September cache it is always
  a token like `'}\n` that includes the following newline. Only
  `action_end` can be checked against the cache. Which is primary is an
  open question for the user.
- `Readout.expected` is September's forced E. `expected_post` is the
  distribution at the step that emitted the digit.
- `HFSession` (`backends/hf_session.py`) prefills a prompt once. A `Branch`
  is the prompt plus tokens fed after it; `score_probs` and `generate` work
  on a copy and never move the branch. Generation-side positions
  (`analysis_end`, `reasoning_end`, `pre_score`) index the tokens after the
  prompt; their residual is the stream at the step that takes the token as
  input, as September stored it. `HFHooksBackend.run` still captures
  prompt-side positions only.
- `backends/hf_patch.py`: `prefill_hooks(backend, patches=..., record=...)`
  overwrites and reads the residual stream at chosen (layer, token index)
  sites during the one prefill run inside the context. Values stay in the
  stream's dtype, so a run patched with its own values is bitwise unchanged.
  It does not act on forward calls that continue from a cache. Which sites
  to patch from which run is experiment logic.
- September's truncation readout (P12) is: analysis tokens, then
  `<|end|><|start|>assistant<|channel|>final<|message|><score>\n` fed in
  **one** forward call. The pre-reasoning forced E feeds
  `<|channel|>final<|message|>` and `<score>\n` in **two** calls. With
  chunked attention the split can move logits slightly, so keep each
  readout's split fixed and recorded.
- `@control_agent` turns the builder signature into a pydantic model and
  serialises it into eval logs. Live objects (backend, probe, store) are
  typed `Any` and marked `exclude=True` for that reason.
- Tests are hermetic: `tests/conftest.py` trains a small BPE tokenizer
  in-process and builds a random 3-layer Llama. `tests/scripted.py` makes
  that model emit a chosen reply by adding a logit bonus.
- Transformers applies the final norm to `hidden_states[-1]`; the hooks
  return the raw last-block output, as September stored it.

## Docs

- `docs/september-notes.md`: how September ran the monitor, E, positions,
  on-disk format.
- `docs/backend-notes.md`: what was checked from source about vLLM-Lens,
  Control Tower and ControlArena, and what is still unrun.
- `docs/injection-setting.md`: design note for the rollout-level injection
  setting (stub only).
- `docs/mechanism-notes.md`: reading guide to the steered-verdict-mechanism
  experiment and what it changes in the three docs above. Not the record;
  that is the experiment's `RESULTS.md`.
- `VERIFY.md`: the standing prompt for the laptop-side review.
