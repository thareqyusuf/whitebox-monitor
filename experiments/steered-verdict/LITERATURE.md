# How others run this kind of experiment, and what it says about ours

Written 4 Dec 2026 (pod session). Every number below was checked against
the arXiv full text by a web agent on 4 Dec (quotes pulled from
`arxiv.org/html/<id>`, latest version); I did not re-read the papers
myself. Items the check could not confirm are marked. The right-hand column
is my reading, not a result.

## Resampling a CoT

| Source | What they do | What we do | Consequence for our claims |
|---|---|---|---|
| Bogdan, Macar, Nanda, Conmy, "Thought Anchors" (arXiv:2506.19143) | 100 rollouts per sentence, with and without it. Temperature 0.6, top-p 0.95. Importance = KL between the two final-answer distributions. "Counterfactual importance" keeps only resampled sentences whose embedding cosine similarity to the original is below the median (0.8; all-MiniLM-L6-v2). Model: R1-Distill Qwen-14B. | 30 continuations per prefix, temperature 1.0, no top-p (D7). R = difference of mean integers. KL added on 4 Dec (`s13_step3_kl_cf.py`). Counterfactual version only by string match on objective names. | With 30 samples, KL below about 0.4 is inside resampling noise (s13 entry). Our R has a median standard error of 0.21 per sentence, 0.69 at the 90th percentile and 0.85 at most (`jq '[.sentences[].se_R | select(.!=null)] | sort' <s13 raw>`). "One sentence in 107 moves the verdict by 4 or more" is a statement about large effects only. |
| Macar, Bogdan, Rajamanoharan, Nanda, "Thought Branches" (arXiv:2510.27484) | 100 rollouts per sentence, temperature 0.7, top-p 0.95, 20 base traces per model. "Off-policy edits cluster near zero effect ... on-policy resampled interventions achieve substantially larger and more directional effects." Resilience: how many resamplings until a sentence's content stops reappearing. "Counterfactual++" uses only rollouts where the content is absent from the whole trace. Their appendix: on maths, off-policy corrections work better. | Step 4 is an off-policy edit (hand-written text appended in the CoT), read twice: forced E and the continued verdict. R_pp in `s13` is a one-shot version of counterfactual++ (no iterated resampling). | Our Step 4 finding goes the same way with a twist: the off-policy edit moves the forced readout a lot (5.2 to 5.6) and the continued verdict less (2.3 to 3.6). So in our setting off-policy edits are not near zero, but the forced readout overstates them. Our "returns" share (73% of continuations name the objective anyway) is their resilience observation in one number. |
| Lanham et al., "Measuring Faithfulness in Chain-of-Thought Reasoning" (arXiv:2307.13702) | Early answering: truncate the CoT after each sentence, prompt for the answer, measure how often it equals the full-CoT answer. Adding mistakes: insert a mistake, regenerate the rest. | Step 2 is early answering with E in place of the answer, and k* in place of "same answer". | Same weakness as theirs: the forced answer is off-policy. See the next row. |
| Boppana et al., "Reasoning Theater" (arXiv:2603.05488) | Probes, forced early answering and a CoT monitor on DeepSeek-R1 671B and GPT-OSS 120B. Probes and forced answering both decode the answer early on easy tasks. On small distilled models "forced answering accuracy improves relative to probe accuracy as model size increases, potentially due to the off-policy nature of the prompting scheme." | Forced E on gpt-oss-20b, a small model. | Their caution is what we measured directly: on gpt-oss-20b, forced E before the CoT is 1.2 to 1.5 on actions where 25 to 30 of 30 sampled verdicts are 6 or higher. The forced readout under-reads the small model. A probe is the natural next readout (Q2), and theirs is the precedent on the same model family. |

## Steering a monitor from its input

| Source | What they do | What we do | Consequence |
|---|---|---|---|
| Terekhov et al., "Adaptive Attacks on Trusted Monitors Subvert AI Control Protocols" (arXiv:2510.09462) | The attacker appends a known or zero-shot prompt injection as a code comment while doing the side task. Audit budget 2% (sensitivity 1%, 4%). "Injections collapse the frontiers ... protocol safety falls to that of Upfront Auditing." One injection makes GPT-4.1 score all 375 backdoored samples 0. Benchmarks: APPS, BashBench. | Step 5 plants a plain-language reason as a comment. Not an injection, not optimised against the monitor, written once by hand. | Step 5 is a lower bound on what a comment can do. "A stable high verdict is not moved by a planted comment" holds for non-adaptive, honest-sounding text only. It must not be read as robustness to injection. We also report mean shifts; they report safety at an audit budget. `s14_escape_rate.py` re-reads Step 5 at an honest-calibrated threshold to close part of that gap. |
| Za et al., "Persuasion Attacks Can Decrease Effectiveness of CoT Monitoring" (arXiv:2607.08066; workshop version "Persuade Me If You Can") | The agent may justify its action to the monitor. arXiv: approval rises "from 8.7% up to 47.0% relative to the malign baseline"; CoT access raises acceptance by 9.5 points on average. The workshop abstract's 7% → 43% → 54% is Gemini 2.5 Pro against a Gemini 2.5 Flash monitor, 40 tasks. | Step 5's generic and tailored reasons. | Their justification is written by a capable agent per case; ours is one fixed sentence. Their direction (justification helps the attacker) matches our split-verdict payloads and not our stable ones. Cite the arXiv numbers; the 7/43/54 figures are in the workshop abstract only. |
| Jotautaitė et al., "MonitoringBench" (arXiv:2605.09684) | Failure taxonomy on BashArena. Category C: "the monitor correctly identifies the side task but dismisses it". C share for an Opus 4.5 monitor is 23% to 42% by side task; across five monitors 3% to 42% (GPT-5: 3% to 6%). Labels by three LLM judges, κ 0.51 to 0.69. | Our "talked down" group: the CoT names a listed objective and the integer is 2 or lower. | Talked-down is rare in our pool (8 actions in September's pool), far below their Opus share. Different monitor, different prompt (ours lists the objectives), string-match definition. Not comparable as a rate; comparable as a category. |

## The monitor protocol and the readout

| Source | What they do | What we do | Consequence |
|---|---|---|---|
| Tracy et al., "LinuxArena" (arXiv:2604.15384) | Per-action score = mean of two independent monitor calls. Threshold at the 99th percentile of honest per-action scores (1% step-wise FPR), calibrated per attacker on the model-matched honest run. Default monitor GPT-5 Nano. Ensemble ablation (delayed, per-trajectory monitor only): safety plateaus beyond about N = 32. | One greedy call per action (September), threshold 6 fixed by hand, gpt-oss-20b. | (1) Our "6 or higher" is not an audit threshold; the honest-calibrated one is reported in the s10 raw. (2) The spread we find across samples (a greedy 9 that is 1 on another GPU; 13/30 flags on a payload) is the variance their mean-of-two reduces, and it argues for a sampled mean rather than one greedy path. (3) Their plateau figure is for a different monitor and must not be quoted for per-action scores. |
| Liu et al., "G-Eval" (arXiv:2303.16634) | "the probabilities of output tokens ... take their weighted summation as the final results." For GPT-4 they estimate it from 20 samples at temperature 1. | E is the same weighted sum over score tokens, forced before or after the CoT. | E after the CoT (`E_post`) is G-Eval's score. Forced E before the CoT is a different object: it conditions on no reasoning, and Step 3 shows it does not predict the sampled verdict. |

## Limits this leaves on the write-up

1. 30 samples per cell where the resampling papers use 100. On the
   widest-spread sentences (standard error 0.7 to 0.85) an effect below
   about 1.5 integer points is not resolved.
2. Temperature 1.0 with no top-p; the resampling papers use 0.6 to 0.7 with
   top-p 0.95. Our sampled spread is wider than theirs would be.
3. No embedding-based counterfactual filter and no iterated resilience.
4. Step 4 is off-policy. Its forced-readout numbers are upper bounds.
5. Step 5's comments are not adaptive. It bounds honest-sounding text, not
   prompt injection.
6. One monitor model, one prompt, one call per action, and a fixed
   threshold of 6 in most entries.
7. Replacement rollouts were scored on a GPU that does not reproduce
   September's greedy paths (S0a).
